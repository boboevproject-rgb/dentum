"""Admin configuration, simulated conversations and signed provider callbacks."""

import hmac
import json
import re
import secrets
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import parse_qsl
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import ClinicContext, get_clinic_context, require_permission
from app.core.auth.router import limiter
from app.core.schemas import ApiResponse
from app.database import get_db

from . import channels, inbox
from .models import ReceptionEvent, ReceptionThread
from .settings import PHONE, callback, choices, opaque, pack, public, read, save, unpack

router = APIRouter(prefix="/reception")
admin = APIRouter(dependencies=[Depends(require_permission("admin.clinic.write"))])
Db = Annotated[AsyncSession, Depends(get_db)]
Context = Annotated[ClinicContext, Depends(get_clinic_context)]


class Preview(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    session_id: UUID | None = None


@admin.get("/settings")
async def get_settings(ctx: Context, db: Db) -> ApiResponse[dict]:
    return ApiResponse(
        data=public(await read(db, ctx.clinic_id), ctx.clinic_id, await choices(db, ctx.clinic_id))
    )


@admin.put("/settings")
async def put_settings(changes: dict, ctx: Context, db: Db) -> ApiResponse[dict]:
    return ApiResponse(data=await save(db, ctx, changes))


@admin.post("/preview")
@limiter.limit("40/minute")
async def preview(request: Request, data: Preview, ctx: Context, db: Db) -> ApiResponse[dict]:
    session = data.session_id or uuid4()
    thread = await inbox.thread_for(db, ctx.clinic_id, "preview", f"{ctx.user_id}:{session}")
    cfg = await read(db, ctx.clinic_id)
    reply = await inbox.answer_for(db, thread, cfg, "preview", data.text, simulate=True)
    inbox.remember(thread, cfg, reply, "", "")
    return ApiResponse(
        data={"text": reply["text"], "status": reply["status"], "session_id": str(session)}
    )


@admin.get("/handoffs")
async def list_handoffs(ctx: Context, db: Db) -> ApiResponse[list[dict]]:
    threads = await db.scalars(
        select(ReceptionThread)
        .where(
            ReceptionThread.clinic_id == ctx.clinic_id,
            ReceptionThread.channel != "preview",
            ReceptionThread.status == "handoff",
        )
        .order_by(ReceptionThread.updated_at.desc())
        .limit(100)
    )
    items = []
    for row in threads:
        details = unpack(row.payload)
        items.append(
            {
                "id": str(row.id),
                "channel": row.channel,
                "reason": row.reason,
                "sender": details.get("sender", ""),
                "text": details.get("text", ""),
                "created_at": row.updated_at.isoformat(),
            }
        )
    return ApiResponse(data=items)


@admin.post("/handoffs/{thread_id}/resolve")
async def resolve(thread_id: UUID, ctx: Context, db: Db) -> ApiResponse[dict]:
    row = await db.scalar(
        select(ReceptionThread)
        .where(
            ReceptionThread.id == thread_id,
            ReceptionThread.clinic_id == ctx.clinic_id,
            ReceptionThread.channel != "preview",
            ReceptionThread.status == "handoff",
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not row:
        raise HTTPException(404, "handoff_not_found")
    row.status, row.payload, row.updated_at = "closed", "", datetime.now(UTC)
    if row.reason != "opt_out":
        row.reason = ""
    return ApiResponse(data={"resolved": True})


router.include_router(admin)


async def _body(request: Request, limit: int) -> bytes:
    raw = bytearray()
    async for part in request.stream():
        if len(raw) + len(part) > limit:
            raise HTTPException(413, "request_too_large")
        raw.extend(part)
    return bytes(raw)


@router.get("/hooks/{clinic_id}/{channel}", include_in_schema=False)
@limiter.limit("60/minute")
async def challenge(request: Request, clinic_id: UUID, channel: str, db: Db) -> PlainTextResponse:
    query = request.query_params
    request.scope["query_string"] = b""
    if channel not in ("whatsapp", "instagram"):
        raise HTTPException(404)
    config = await read(db, clinic_id)
    expected = config.get("wa_verify_token" if channel == "whatsapp" else "ig_verify_token")
    value = query.get("hub.challenge", "")
    if (
        not expected
        or not config.get(channel + "_enabled")
        or query.get("hub.mode") != "subscribe"
        or not hmac.compare_digest(expected.encode(), query.get("hub.verify_token", "").encode())
        or not 1 <= len(value) <= 256
    ):
        raise HTTPException(403, "verification_failed")
    return PlainTextResponse(value)


@router.post("/hooks/{clinic_id}/voice", include_in_schema=False)
@router.post("/hooks/{clinic_id}/voice/{turn}", include_in_schema=False)
@limiter.limit("180/minute")
async def voice(request: Request, clinic_id: UUID, db: Db, turn: str = "") -> Response:
    cfg = await read(db, clinic_id)
    base = callback(clinic_id, "voice")
    url = base + ("/" + turn if turn else "")
    if (
        request.url.query
        or not cfg.get("enabled")
        or (turn and not re.fullmatch(r"[a-f0-9]{32}", turn))
    ):
        raise HTTPException(403, "verification_failed")
    try:
        fields = parse_qsl(
            (await _body(request, 32768)).decode("utf8"), keep_blank_values=True, max_num_fields=160
        )
    except ValueError:
        raise HTTPException(400, "invalid_form") from None
    params = dict(fields)
    if (
        len(params) != len(fields)
        or not channels.verify_voice(
            cfg, url, params, request.headers.get("X-Twilio-Signature", "")
        )
        or not re.fullmatch(r"CA[0-9a-fA-F]{32}", params.get("CallSid", ""))
    ):
        raise HTTPException(403, "verification_failed")
    call = params["CallSid"]
    sender = params.get("From", "")
    # Some mobile and fixed-line operators substitute the forwarding number
    # for caller ID. Do not create patient profiles using a clinic number.
    if not PHONE.fullmatch(sender) or sender in {
        params.get("ForwardedFrom"),
        cfg.get("voice_number"),
        cfg.get("handoff_number"),
    }:
        sender = ""
    thread = await inbox.thread_for(db, clinic_id, "voice", call)
    key = opaque(clinic_id, "voice", call, turn)
    replay = await db.scalar(
        select(ReceptionEvent).where(
            ReceptionEvent.clinic_id == clinic_id,
            ReceptionEvent.channel == "voice",
            ReceptionEvent.event_key == key,
        )
    )
    if replay:
        return Response(unpack(replay.payload)["xml"], media_type="application/xml")
    current = unpack(thread.payload)
    if turn and (
        thread.status != "active" or current.get("turn") != turn or current.get("caller") != sender
    ):
        raise HTTPException(409, "invalid_turn")
    # Initial callbacks only start a conversation. A new nonce is bound to
    # this specific call and utterance, including the final confirmation.
    digits, speech = params.get("Digits", "").strip(), params.get("SpeechResult", "").strip()
    text = (digits or speech) if turn else ""
    count = current.get("count", 0) + 1
    if (
        count > 25
        or len(text) > 1000
        or (digits and (speech or not re.fullmatch(r"[0-9]", digits)))
        or (turn and not text and current.get("silence"))
        or (turn and current.get("revision") != cfg.get("revision"))
    ):
        reply = inbox.handoff("operator")
    elif turn and not text:
        reply = {
            "status": "active",
            "text": "Повторите, пожалуйста."
            if cfg["voice_language"] == "ru-RU"
            else "Please repeat.",
            "state": current.get("state", {}),
        }
    else:
        reply = await inbox.answer_for(db, thread, cfg, sender, text)
    if cfg["voice_language"] == "en-US" and reply["text"] == inbox.STAFF:
        reply["text"] = "I will pass this request to the clinic team."
    nonce = secrets.token_hex(16)
    inbox.remember(
        thread,
        cfg,
        reply,
        sender,
        text,
        turn=nonce,
        caller=sender,
        silence=bool(turn and not text),
        count=count,
    )
    xml = channels.voice_xml(cfg, base + "/" + nonce, reply["text"], reply["status"])
    db.add(
        ReceptionEvent(
            clinic_id=clinic_id,
            thread_id=thread.id,
            channel="voice",
            event_key=key,
            status="done",
            payload=pack({"xml": xml}),
        )
    )
    await db.commit()
    return Response(xml, media_type="application/xml")


@router.post("/hooks/{clinic_id}/{channel}", include_in_schema=False)
@limiter.limit("300/minute")
async def messages(
    request: Request, clinic_id: UUID, channel: str, background: BackgroundTasks, db: Db
) -> dict:
    if channel not in ("whatsapp", "instagram"):
        raise HTTPException(404)
    raw = await _body(request, 512 * 1024)
    cfg = await read(db, clinic_id)
    if not channels.verify_meta(cfg, channel, raw, request.headers.get("X-Hub-Signature-256", "")):
        raise HTTPException(403, "verification_failed")
    if not cfg.get("enabled"):
        return {"ok": True}
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError
    except (ValueError, RecursionError):
        raise HTTPException(400, "invalid_payload") from None
    items = channels.parse_meta(cfg, channel, payload)
    if items:
        await inbox.queue(db, clinic_id, cfg, items)
        await db.commit()
        background.add_task(inbox.drain)
    return {"ok": True}
