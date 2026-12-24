"""Opt-in telephone speech. No provider URL, voice, or API key is supplied by callers.

Twilio <Play> fetches a short-lived, encrypted prompt by a random opaque handle.
The signed call handler checks replay and consent before touching a recording.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.router import limiter
from app.database import get_db

from . import channels
from .engine import is_confirmation
from .models import ReceptionEvent
from .recordings import cleanup_router, get_clip
from .settings import callback, opaque, pack, read, unpack

router = APIRouter()
router.include_router(cleanup_router)
logger = logging.getLogger(__name__)
CONSENT_TG = (
    "Салом. Ман ёвари маҷозии клиника ҳастам. "
    "Барои шинохтани нутқ ҷавобҳои кӯтоҳи шумо сабт шуда, "
    "ба Twilio ва ElevenLabs барои коркард фиристода мешаванд. "
    "Агар розӣ бошед, тугмаи якро пахш кунед. "
    "Барои суҳбат бо корманд бе сабт тугмаи сифрро пахш кунед."
)
MEDIA_TTL = timedelta(minutes=3)
_LANGUAGES = {"tg-TJ": "tg", "en-US": "en", "ru-RU": "ru"}
_LIMIT = 1_000_000
_VOICE_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")
_slots = asyncio.Semaphore(6)


class VoiceXML(str):
    """An unavailable local-language voice requires a staff handoff."""

    failed: bool = False


def _active(config: dict) -> bool:
    return bool(
        config.get("enabled")
        and (config.get("voice_enabled") or config.get("outbound_enabled"))
        and config.get("voice_provider") == "elevenlabs"
        and config.get("elevenlabs_api_key")
        and _VOICE_ID.fullmatch(config.get("elevenlabs_voice_id") or "")
    )


async def _speak(config: dict, text: str) -> bytes:
    # Only the current prepared prompt goes to the provider. No caller identity,
    # user-supplied conversation history, tools, or authorization headers from Twilio.
    if not _active(config) or not 0 < len(text.strip()) <= 1250:
        raise ValueError("speech_unavailable")
    voice = config["elevenlabs_voice_id"]
    lang = _LANGUAGES[config["voice_language"]]
    async with (
        asyncio.timeout(4),
        _slots,
        httpx.AsyncClient(timeout=3.8, follow_redirects=False, trust_env=False) as client,
        client.stream(
            "POST",
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice}",
            params={"output_format": "mp3_44100_128"},
            headers={"xi-api-key": config["elevenlabs_api_key"], "Accept": "audio/mpeg"},
            json={"text": text, "model_id": "eleven_v3", "language_code": lang},
        ) as response,
    ):
        response.raise_for_status()
        if response.headers.get("content-type", "").partition(";")[0] != "audio/mpeg":
            raise ValueError("invalid_speech")
        audio = bytearray()
        async for chunk in response.aiter_bytes():
            if len(audio) + len(chunk) > _LIMIT:
                raise ValueError("invalid_speech")
            audio.extend(chunk)
    if len(audio) < 4 or not (audio.startswith(b"ID3") or (audio[0] == 255 and audio[1] >= 224)):
        raise ValueError("invalid_speech")
    return bytes(audio)


async def _transcribe(config: dict, clip: bytes) -> str:
    if not _active(config) or config.get("voice_language") != "tg-TJ":
        raise ValueError("recognition_disabled")
    async with (
        asyncio.timeout(3),
        _slots,
        httpx.AsyncClient(timeout=2.8, follow_redirects=False, trust_env=False) as client,
    ):
        response = await client.post(
            "https://api.elevenlabs.io/v1/speech-to-text",
            headers={"xi-api-key": config["elevenlabs_api_key"]},
            files={"file": ("clip.wav", clip, "audio/wav")},
            data={"model_id": "scribe_v2", "language_code": "tgk", "tag_audio_events": "false"},
        )
        response.raise_for_status()
        result = response.json()
    text = result.get("text") if isinstance(result, dict) else None
    if (
        not isinstance(text, str)
        or len(text) > 1000
        or result.get("language_code") not in ("tg", "tgk")
        or float(result.get("language_probability", 1)) < 0.5
    ):
        raise ValueError("invalid_transcript")
    return " ".join(text.split())


def confident(params: dict) -> bool:
    """An uncertain speech match must not create or confirm an appointment."""
    try:
        return 0.80 <= float(params.get("Confidence", "")) <= 1.0
    except (ValueError, TypeError):
        return False


async def input_for(
    cfg: dict,
    params: dict[str, str],
    *,
    consented: bool = False,
    db: AsyncSession | None = None,
    clinic_id: UUID | None = None,
) -> tuple[str, str]:
    """Called only on a verified, non-replayed turn. Never treat an error as 'yes'."""
    digits = params.get("Digits", "").strip()
    speech = params.get("SpeechResult", "").strip()
    if cfg.get("voice_language") != "tg-TJ":
        if digits and speech:
            return "0", ""
        if speech and is_confirmation(speech) and not confident(params):
            return "", ""
        return digits, speech
    if not consented:
        if speech or params.get("RecordingSid") or params.get("RecordingUrl"):
            return "0", ""
        return digits, ""
    if not cfg.get("voice_enabled") or not _active(cfg) or speech:
        return "0", ""
    try:
        if params.get("RecordingSid") or params.get("RecordingUrl"):
            clip = await get_clip(cfg, params, db=db, clinic_id=clinic_id, download=not digits)
            if not digits and clip:
                return "", await _transcribe(cfg, clip)
        return (digits, "") if not digits or re.fullmatch(r"\d", digits) else ("0", "")
    except (ValueError, TypeError, KeyError, httpx.HTTPError, TimeoutError, RecursionError) as exc:
        logger.warning("Reception speech needs staff (%s)", type(exc).__name__)
        return "0", ""


async def render(
    db: AsyncSession,
    clinic_id: UUID,
    cfg: dict,
    action_url: str,
    text: str,
    status: str,
    *,
    consented: bool = False,
    call_sid: str = "",
) -> VoiceXML:
    """Synthesize once, even if Twilio retries a callback or downloads a prompt twice."""
    if not cfg.get("enabled") or not (cfg.get("voice_enabled") or cfg.get("outbound_enabled")):
        return VoiceXML("<Response><Hangup /></Response>")
    tajik = cfg.get("voice_language") == "tg-TJ"
    if not tajik and cfg.get("voice_provider") != "elevenlabs":
        return VoiceXML(channels.voice_xml(cfg, action_url, text, status))
    try:
        clip = await _speak(cfg, text)
    except (ValueError, KeyError, httpx.HTTPError, TimeoutError) as exc:
        logger.warning("Reception voice fallback (%s)", type(exc).__name__)
        xml = VoiceXML(channels.voice_xml(cfg, action_url, text, status))
        xml.failed = tajik
        return xml

    handle = secrets.token_hex(24)
    db.add(
        ReceptionEvent(
            clinic_id=clinic_id,
            channel="voice_media",
            thread_id=uuid4(),
            event_key=opaque(clinic_id, "voice_media", handle),
            status="media",
            created_at=datetime.now(UTC),
            payload=pack(
                {"audio": base64.b64encode(clip).decode(), "revision": cfg.get("revision")}
            ),
        )
    )
    cleanup = ""
    if (
        tajik
        and consented
        and cfg.get("voice_enabled")
        and re.fullmatch(r"CA[a-fA-F0-9]{32}", call_sid)
    ):
        proof = opaque(clinic_id, "speech-cleanup", call_sid)
        cleanup = callback(clinic_id, f"speech-cleanup/{proof}")
    playback = callback(clinic_id, f"speech/{handle}.mp3")
    return VoiceXML(
        channels.voice_xml(cfg, action_url, "", status, playback=playback, record_cleanup=cleanup)
    )


@router.get("/hooks/{clinic_id}/speech/{handle}.mp3", include_in_schema=False)
@limiter.limit("360/minute")
async def play(
    request: Request, clinic_id: UUID, handle: str, db: Annotated[AsyncSession, Depends(get_db)]
) -> Response:
    # Twilio fetches a Play URL separately from the signed POST. The bearer
    # handle is random, expires quickly and cannot authorize a paid synthesis.
    if request.url.query or not re.fullmatch("[a-f0-9]{48}", handle):
        raise HTTPException(404)
    event = await db.scalar(
        select(ReceptionEvent).where(
            ReceptionEvent.clinic_id == clinic_id,
            ReceptionEvent.channel == "voice_media",
            ReceptionEvent.status == "media",
            ReceptionEvent.event_key == opaque(clinic_id, "voice_media", handle),
            ReceptionEvent.created_at >= datetime.now(UTC) - MEDIA_TTL,
        )
    )
    if not event:
        raise HTTPException(404)
    config = await read(db, clinic_id)
    payload = unpack(event.payload)
    if not _active(config) or config.get("revision") != payload["revision"]:
        raise HTTPException(404)
    return Response(
        base64.b64decode(payload["audio"], validate=True),
        media_type="audio/mpeg",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Robots-Tag": "noindex, noarchive",
        },
    )
