"""Short, consented Tajik voice turns. Restrict downloads and deletion to our Record verbs."""

from __future__ import annotations

import asyncio
import hmac
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import parse_qsl
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.router import limiter
from app.database import async_session_maker, get_db

from . import channels
from .models import ReceptionEvent
from .settings import callback, opaque, pack, read, unpack

cleanup_router = APIRouter()
logger = logging.getLogger(__name__)
_API = "https://api.twilio.com/2010-04-01/Accounts/"
_MAX_BYTES = 256 * 1024  # Record maxLength=12, mono, 8 kHz, 16-bit PCM.


def _identity(cfg: dict, params: dict) -> dict:
    account = cfg.get("twilio_account_sid", "")
    call = params.get("CallSid", "")
    sid = params.get("RecordingSid", "")
    url = params.get("RecordingUrl", "")
    if (
        not cfg.get("twilio_auth_token")
        or not re.fullmatch(r"AC[a-fA-F0-9]{32}", account)
        or params.get("AccountSid") != account
        or not re.fullmatch(r"CA[a-fA-F0-9]{32}", call)
    ):
        raise ValueError("unexpected_turn")
    # Some <Record> action requests carry RecordingUrl but not RecordingSid.
    # Do not use that URL for I/O; derive a SID only from the canonical prefix.
    base = f"{_API}{account}/Recordings/"
    if url and not sid:
        sid = url.removeprefix(base).removesuffix(".wav")
    if not re.fullmatch(r"RE[a-fA-F0-9]{32}", sid) or (
        url and url not in {base + sid, base + sid + ".wav"}
    ):
        raise ValueError("unexpected_recording")
    return {"AccountSid": account, "CallSid": call, "RecordingSid": sid}


async def _queue_cleanup(db: AsyncSession, clinic_id: UUID, ids: dict) -> None:
    await db.execute(
        insert(ReceptionEvent)
        .values(
            id=uuid4(),
            clinic_id=clinic_id,
            channel="voice_cleanup",
            thread_id=uuid4(),
            event_key=opaque(clinic_id, "voice_cleanup", ids["RecordingSid"]),
            status="cleanup",
            payload=pack(ids),
            created_at=datetime.now(UTC),
        )
        .on_conflict_do_nothing(constraint="uq_reception_event")
    )


async def _read_or_delete(
    cfg: dict, ids: dict, *, download: bool, retry_missing: bool
) -> tuple[bytes, bool]:
    """Verify API metadata before touching the audio, even with a signed callback."""
    account, call, sid = ids["AccountSid"], ids["CallSid"], ids["RecordingSid"]
    base = f"{_API}{account}/Recordings/{sid}"
    auth = httpx.BasicAuth(account, cfg["twilio_auth_token"])
    audio = bytearray()
    async with (
        asyncio.timeout(3.2),
        httpx.AsyncClient(
            auth=auth, timeout=1.8, follow_redirects=False, trust_env=False
        ) as client,
    ):
        # The action callback can arrive just before the new clip is published.
        for attempt in range(3 if retry_missing else 1):
            if attempt:
                await asyncio.sleep(0.2 * attempt)
            response = await client.get(base + ".json")
            if response.status_code == 404:
                if not retry_missing:
                    return b"", True
                continue
            response.raise_for_status()
            data = response.json()
            if (
                not isinstance(data, dict)
                or data.get("account_sid") != account
                or data.get("sid") != sid
                or data.get("call_sid") != call
                or data.get("source") != "RecordVerb"
            ):
                raise ValueError("recording_mismatch")
            if data.get("status") == "completed":
                break
        else:
            raise ValueError("recording_not_ready")

        try:
            if download and int(data.get("duration", -1)) != 0:
                if not 1 <= int(data.get("duration", -1)) <= 12:
                    raise ValueError("recording_duration")
                async with client.stream("GET", base + ".wav") as media:
                    media.raise_for_status()
                    async for part in media.aiter_bytes():
                        if len(audio) + len(part) > _MAX_BYTES:
                            raise ValueError("recording_too_large")
                        audio.extend(part)
                if channels.detect_audio_mime(bytes(audio)) != "audio/wav":
                    raise ValueError("invalid_wav")
        finally:
            deletion = await client.delete(base + ".json")
        return bytes(audio), deletion.status_code in (200, 204, 404)


async def get_clip(
    cfg: dict,
    params: dict,
    *,
    db: AsyncSession | None,
    clinic_id: UUID | None,
    download: bool,
) -> bytes:
    ids = _identity(cfg, params)
    removed = False
    try:
        audio, removed = await _read_or_delete(cfg, ids, download=download, retry_missing=True)
        return audio
    finally:
        if not removed and db is not None and clinic_id:
            await _queue_cleanup(db, clinic_id, ids)


@cleanup_router.post("/hooks/{clinic_id}/speech-cleanup/{proof}", include_in_schema=False)
@limiter.limit("180/minute")
async def schedule_cleanup(
    request: Request, clinic_id: UUID, proof: str, db: Annotated[AsyncSession, Depends(get_db)]
) -> Response:
    """A completion callback also covers hang-ups or interrupted action requests."""
    cfg = await read(db, clinic_id)
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 32768:
            raise HTTPException(413)
        raw.extend(chunk)
    try:
        fields = parse_qsl(raw.decode(), keep_blank_values=True, max_num_fields=160)
        params = dict(fields)
        ids = _identity(cfg, params)
    except ValueError:
        raise HTTPException(403, "verification_failed") from None
    if (
        request.url.query
        or len(params) != len(fields)
        or params.get("RecordingStatus") != "completed"
        or not re.fullmatch(r"[a-f0-9]{64}", proof)
        or not hmac.compare_digest(proof, opaque(clinic_id, "speech-cleanup", ids["CallSid"]))
        or not channels.signed_twilio_form(
            cfg["twilio_auth_token"],
            callback(clinic_id, "speech-cleanup/" + proof),
            params,
            request.headers.get("X-Twilio-Signature", ""),
        )
    ):
        raise HTTPException(403, "verification_failed")
    await _queue_cleanup(db, clinic_id, ids)
    await db.commit()
    return Response(status_code=204)


async def purge_recordings() -> None:
    """Delay the backup cleanup until the synchronous action has had time to finish."""
    async with async_session_maker() as db:
        ids = (
            await db.scalars(
                select(ReceptionEvent.id)
                .where(
                    ReceptionEvent.channel == "voice_cleanup",
                    ReceptionEvent.status == "cleanup",
                    ReceptionEvent.created_at < datetime.now(UTC) - timedelta(minutes=1),
                )
                .order_by(ReceptionEvent.created_at)
                .limit(50)
            )
        ).all()
    for event_id in ids:
        try:
            async with async_session_maker.begin() as db:
                row = await db.scalar(
                    select(ReceptionEvent)
                    .where(
                        ReceptionEvent.id == event_id,
                        ReceptionEvent.status == "cleanup",
                    )
                    .with_for_update(skip_locked=True)
                    .execution_options(populate_existing=True)
                )
                if row is None:
                    continue
                cfg = await read(db, row.clinic_id)
                payload = unpack(row.payload)
                ids_for_call = _identity(cfg, payload)
                _, removed = await _read_or_delete(
                    cfg, ids_for_call, download=False, retry_missing=False
                )
                if removed:
                    row.status, row.payload = "deleted", ""
        except (ValueError, HTTPException, httpx.HTTPError, TimeoutError, RecursionError) as exc:
            logger.warning("Temporary recording cleanup postponed (%s)", type(exc).__name__)
