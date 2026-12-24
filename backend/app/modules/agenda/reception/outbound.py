"""Signed, clinic-bound callback handling and staff-only outbound controls."""

import base64
import hmac
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import parse_qsl, urlsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import ClinicContext, get_clinic_context, require_permission
from app.core.auth.models import Clinic
from app.core.auth.router import limiter
from app.core.schemas import ApiResponse
from app.database import get_db
from app.modules.agenda.service import AppointmentService

from . import engine, inbox, voice
from .engine_slots import timezone
from .models import ReceptionEvent
from .outbound_models import OutboundCall
from .outbound_queue import (
    ACTIVE,
    CALL_SID,
    consent_details,
    current,
    enabled,
    inspect_queue,
    matching_consent,
    phone,
    route,
)
from .outbound_queue import (
    dispatch as dispatch,
)
from .settings import opaque, pack, read, unpack

router = APIRouter()
admin = APIRouter(
    prefix="/outbound", dependencies=[Depends(require_permission("admin.clinic.write"))]
)
Db = Annotated[AsyncSession, Depends(get_db)]
Context = Annotated[ClinicContext, Depends(get_clinic_context)]
_END = "<Response><Hangup /></Response>"
_TERMINAL = {"completed", "busy", "no-answer", "canceled", "failed"}


class ConsentChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool
    phone_token: str = Field(pattern="^[0-9a-f]{64}$")


@admin.get("/preview")
async def preview(ctx: Context, db: Db) -> ApiResponse[dict]:
    cfg = await read(db, ctx.clinic_id)
    report, _ = await inspect_queue(db, ctx.clinic, cfg, datetime.now(UTC))
    return ApiResponse(data=report)


@admin.get("/consents/{patient_id}", dependencies=[Depends(require_permission("patients.read"))])
async def consent(patient_id: UUID, ctx: Context, db: Db) -> ApiResponse[dict]:
    return ApiResponse(data=await consent_details(db, ctx.clinic_id, patient_id))


@admin.put("/consents/{patient_id}", dependencies=[Depends(require_permission("patients.read"))])
async def set_consent(
    patient_id: UUID, change: ConsentChange, ctx: Context, db: Db
) -> ApiResponse[dict]:
    return ApiResponse(
        data=await consent_details(db, ctx.clinic_id, patient_id, change, ctx.user_id)
    )


router.include_router(admin)


async def _verified(request: Request, cfg: dict, url: str) -> dict[str, str]:
    denied = HTTPException(403, "verification_failed")
    if request.url.query or not cfg.get("twilio_auth_token"):
        raise denied
    raw = bytearray()
    async for part in request.stream():
        if len(raw) + len(part) > 32768:
            raise HTTPException(413, "request_too_large")
        raw.extend(part)
    try:
        fields = parse_qsl(raw.decode(), keep_blank_values=True, max_num_fields=160)
    except ValueError:
        raise HTTPException(400, "invalid_form") from None
    params = dict(fields)
    parts = urlsplit(url)
    if (
        len(params) != len(fields)
        or parts.scheme != "https"
        or not parts.hostname
        or parts.username
        or parts.fragment
        or params.get("Direction") != "outbound-api"
        or params.get("AccountSid") != cfg.get("twilio_account_sid")
        or params.get("From") != cfg.get("voice_number")
        or not params.get("To")
        or not CALL_SID.fullmatch(params.get("CallSid", ""))
    ):
        raise denied
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    signed = parts._replace(netloc=host).geturl() + "".join(k + params[k] for k in sorted(params))
    expected = base64.b64encode(
        hmac.digest(cfg["twilio_auth_token"].encode(), signed.encode(), "sha1")
    )
    if not hmac.compare_digest(expected, request.headers.get("X-Twilio-Signature", "").encode()):
        raise denied
    return params


def _status(call: OutboundCall, params: dict) -> None:
    # Twilio posts independent callbacks; delayed ringing must never undo completion.
    state = params.get("CallStatus", "")
    if state == "initiated":
        state = "dialing"
    if state not in (*ACTIVE, *_TERMINAL):
        raise HTTPException(400, "invalid_call_status")
    if state == "completed" and (call.state not in _TERMINAL or call.state == state):
        duration = params.get("CallDuration", "")
        if re.fullmatch(r"[0-9]{1,6}", duration) and call.duration_seconds is None:
            call.duration_seconds = int(duration)
    if call.state in _TERMINAL:
        return
    if state in _TERMINAL:
        call.state = state
        if call.outcome == "pending":
            call.outcome = "failed" if state == "failed" else "no_response"
    elif call.state == "unknown" or ACTIVE.index(state) > ACTIVE.index(call.state):
        call.state = state


def _message(language: str, kind: str, local: datetime) -> str:
    # Do not disclose a time until a human explicitly accepts the reminder.
    when = engine._label(
        {"start": local.isoformat(), "zone": str(local.tzinfo)}, language[:2], voice=True
    )
    messages = {
        "start": (
            "Здравствуйте. Это виртуальный регистратор. Если вы ждёте напоминание о записи, нажмите один или скажите да. Для связи с сотрудником нажмите ноль. Чтобы отключить звонки, нажмите девять.",
            "Hello. This is an automated receptionist. If you are expecting an appointment reminder, press one or say yes. Press zero for staff, or nine to stop automated calls.",
            "Салом. Ман бақайдгирандаи маҷозӣ ҳастам. Агар ёдрасии қабулро интизор бошед, рақами якро пахш кунед. Барои тамос бо корманд сифр ва барои қатъи зангҳои худкор нуҳро пахш кунед.",
        ),
        "confirm": (
            f"Ваша запись {when} по времени клиники. Чтобы подтвердить, нажмите один или скажите подтверждаю. Если прийти не сможете, нажмите два. Для связи с сотрудником нажмите ноль. Для отключения звонков нажмите девять.",
            f"Your appointment is on {when} clinic time. Press one or say confirm to confirm, two if you cannot attend, zero for staff, or nine to stop automated calls.",
            f"Қабули шумо рӯзи {when} бо вақти дармонгоҳ аст. Барои тасдиқ як, агар омада натавонед ду, барои тамос бо корманд сифр ва барои қатъи зангҳо нуҳро пахш кунед.",
        ),
        "confirmed": (
            "Спасибо. Вы подтвердили запись. До встречи!",
            "Thank you. Your appointment is confirmed. Goodbye.",
            "Ташаккур. Қабули шумо тасдиқ шуд. То дидор!",
        ),
        "declined": (
            "Передам ваш ответ сотруднику для уточнения. Запись пока не отменена.",
            "Staff will review your request. The appointment has not been canceled.",
            "Ҷавоби шуморо ба корманд мерасонам. Қабул ҳоло бекор нашудааст.",
        ),
        "handoff": (
            "Передаю обращение сотруднику.",
            "I will pass your request to a member of staff.",
            "Муроҷиататонро ба корманд мерасонам.",
        ),
        "opted_out": (
            "Автоматические звонки отключены.",
            "Automated calls are now disabled.",
            "Зангҳои худкор қатъ шуданд.",
        ),
    }
    return messages[kind][{"ru-RU": 0, "en-US": 1, "tg-TJ": 2}[language]]


async def _staff(
    db: AsyncSession, call: OutboundCall, cfg: dict, number: str, local: datetime
) -> None:
    thread = await inbox.thread_for(db, call.clinic_id, "voice", f"outbound:{call.id}")
    message = (
        "Не сможет прийти, свяжитесь для уточнения"
        if call.outcome == "declined"
        else "Нужна помощь регистратора"
    )
    inbox.remember(
        thread, cfg, inbox.handoff("operator"), number, f"{message} · {local:%d.%m.%Y %H:%M}"
    )


async def _respond(
    db: AsyncSession, call: OutboundCall, cfg: dict, params: dict, now: datetime
) -> str:
    if now - call.created_at > timedelta(minutes=10):
        call.outcome = "stale"
        return _END
    active = await current(db, call, cfg, now)
    if not active:
        # Revoking the original permission must still work if the appointment
        # or settings changed after the patient heard the previous prompt.
        call.outcome = "stale"
        if call.stage != "start" and params.get("Digits") == "9":
            consent = await matching_consent(db, call)
            if consent:
                consent.enabled, consent.revision, consent.changed_by = False, uuid4(), None
                call.outcome = "opted_out"
        return _END
    appointment, patient, consent = active
    clinic = await db.get(Clinic, call.clinic_id)
    local = call.scheduled_for.astimezone(timezone(clinic))
    call.state = "in-progress"
    if call.stage == "start":
        call.stage = "identify"
    else:
        digits, speech = await voice.input_for(cfg, params)
        answer = " ".join((digits or speech).split()).casefold().strip(".!, ")
        if answer == "9" or engine.is_opt_out(answer) or answer in {"не звоните", "stop calling"}:
            consent.enabled, consent.revision, consent.changed_by = False, uuid4(), None
            call.outcome = "opted_out"
        elif answer in {"0", "operator", "оператор", "сотрудник"} or engine.clinical_reason(answer):
            call.outcome = "handoff"
        elif answer in {"2", "нет", "no", "не смогу", "отказываюсь", "cancel"}:
            call.outcome = "declined" if call.stage == "confirm" else "no_response"
        elif answer in {
            "1",
            "yes",
            "да",
            "confirm",
            "подтверждаю",
            "да подтверждаю",
            "i confirm",
        } and (digits == "1" or voice.confident(params)):
            if call.stage == "identify":
                call.stage = "confirm"
                call.attempts = 0
            else:
                await AppointmentService.transition(
                    db, appointment, "confirmed", note="voice-confirmation"
                )
                call.outcome = "confirmed"
        else:
            call.attempts += 1
            if call.attempts >= 2:
                call.outcome = "handoff" if answer else "no_response"
    if call.outcome == "no_response":
        return _END
    status = "active" if call.outcome == "pending" else call.outcome
    kind = ("start" if call.stage == "identify" else "confirm") if status == "active" else status
    call.turn = secrets.token_hex(16) if status == "active" else ""
    xml = await voice.render(
        db,
        call.clinic_id,
        cfg,
        route(call.clinic_id, call.id, call.turn),
        _message(call.language, kind, local),
        status,
        call_sid=params["CallSid"],
    )
    if getattr(xml, "failed", False) and call.outcome == "pending":
        call.outcome = "handoff"
    if call.outcome in {"declined", "handoff"}:
        await _staff(db, call, cfg, phone(patient), local)
    return str(xml)


@router.post("/hooks/{clinic_id}/outbound/{call_id}/{step}", include_in_schema=False)
@limiter.limit("240/minute")
async def webhook(request: Request, clinic_id: UUID, call_id: UUID, step: str, db: Db) -> Response:
    cfg = await read(db, clinic_id)
    params = await _verified(request, cfg, route(clinic_id, call_id, step))
    call = await db.scalar(
        select(OutboundCall)
        .where(OutboundCall.clinic_id == clinic_id, OutboundCall.id == call_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    key = opaque("outbound", params["CallSid"])
    if (
        not call
        or call.provider_key not in (None, key)
        or call.state in ("skipped", "queued")
        or call.phone_key != opaque(clinic_id, "outbound-phone", params["To"])
    ):
        raise HTTPException(403, "verification_failed")
    call.provider_key = key
    if step == "status":
        _status(call, params)
        return Response(status_code=204)
    changed = not enabled(cfg) or str(call.config_revision) != cfg.get("revision")
    revoke = params.get("Digits") == "9" and step == call.turn and call.outcome == "pending"
    if call.state in _TERMINAL or (changed and not revoke):
        return Response(_END, media_type="application/xml")
    event_key = opaque(clinic_id, call_id, step, key)
    replay = await db.scalar(
        select(ReceptionEvent).where(
            ReceptionEvent.clinic_id == clinic_id,
            ReceptionEvent.channel == "outbound",
            ReceptionEvent.event_key == event_key,
        )
    )
    if replay:
        return Response(unpack(replay.payload)["xml"], media_type="application/xml")
    expected = "start" if call.stage == "start" else call.turn
    if call.outcome != "pending" or step != expected:
        raise HTTPException(409, "invalid_turn")
    xml = await _respond(db, call, cfg, params, datetime.now(UTC))
    db.add(
        ReceptionEvent(
            clinic_id=clinic_id,
            channel="outbound",
            thread_id=call.id,
            event_key=event_key,
            status="done",
            payload=pack({"xml": xml}),
        )
    )
    # The patient's confirmation must commit before Twilio can announce success.
    await db.commit()
    return Response(xml, media_type="application/xml")
