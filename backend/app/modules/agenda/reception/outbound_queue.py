"""Consent and durable, at-most-once scheduling for appointment confirmations."""

import logging
import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.models import Clinic, ClinicMembership, User
from app.core.auth.rbac import has_permission_for
from app.database import async_session_maker
from app.modules.agenda.models import Appointment
from app.modules.patients.models import Patient

from .engine_slots import timezone
from .models import ReceptionSettings
from .outbound_models import OutboundCall, OutboundConsent
from .settings import PHONE, callback, opaque, read

logger = logging.getLogger(__name__)
ACTIVE = ("queued", "dialing", "ringing", "in-progress")
CALL_SID = re.compile("CA[0-9a-fA-F]{32}")


def enabled(cfg: dict) -> bool:
    return all(cfg.get(k) is True for k in ("enabled", "voice_enabled", "outbound_enabled"))


def phone(patient: Patient) -> str:
    value = re.sub(r"[ ()\-]", "", patient.phone or "")
    return value if PHONE.fullmatch(value) else ""


def phone_key(patient: Patient) -> str:
    return opaque(patient.clinic_id, "outbound-phone", phone(patient))


def _digits():
    return func.right(func.regexp_replace(Patient.phone, "[^0-9]", "", "g"), 9)


async def _shared(db: AsyncSession, clinic_id: UUID, suffixes: set[str]) -> set[str]:
    if not suffixes:
        return set()
    suffix = _digits()
    rows = await db.scalars(
        select(suffix)
        .where(Patient.clinic_id == clinic_id, suffix.in_(suffixes))
        .group_by(suffix)
        .having(func.count() > 1)
    )
    return set(rows)


def _reason(patient: Patient, consent: OutboundConsent | None, cfg: dict, shared: set[str]) -> str:
    number = phone(patient)
    if patient.status != "active":
        return "inactive"
    if patient.do_not_contact:
        return "do_not_contact"
    if not number or number in (cfg.get("voice_number"), cfg.get("handoff_number")):
        return "invalid_phone"
    if number[1:][-9:] in shared:
        return "shared_phone"
    if not consent or consent.phone_key != phone_key(patient):
        return "no_consent"
    return "ready" if consent.enabled else "opted_out"


async def consent_details(
    db: AsyncSession, clinic_id: UUID, patient_id: UUID, change=None, actor=None
) -> dict:
    patient = await db.scalar(
        select(Patient)
        .where(Patient.clinic_id == clinic_id, Patient.id == patient_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not patient:
        raise HTTPException(404, "patient_not_found")
    row = await db.get(
        OutboundConsent, (clinic_id, patient_id), populate_existing=True, with_for_update=True
    )
    number = phone(patient)
    cfg = await read(db, clinic_id)
    shared = await _shared(db, clinic_id, {number[1:][-9:]})

    def token():
        # A stale form cannot silently reactivate consent after an opt-out.
        return opaque(clinic_id, patient_id, phone_key(patient), row.revision if row else "")

    if change is not None:
        if change.phone_token != token():
            raise HTTPException(409, "consent_changed")
        reason = _reason(patient, row, cfg, shared)
        if change.enabled and reason not in ("ready", "no_consent", "opted_out"):
            raise HTTPException(409, reason)
        if not row:
            row = OutboundConsent(clinic_id=clinic_id, patient_id=patient_id)
            db.add(row)
        row.enabled = change.enabled
        row.phone_key = phone_key(patient)
        row.changed_by = actor
        row.revision = uuid4()
        await db.flush()
    return {
        "patient_id": str(patient_id),
        "enabled": bool(row and row.enabled and row.phone_key == phone_key(patient)),
        "phone_hint": "+•••" + number[-4:] if number else "",
        "phone_token": token(),
        "reason": _reason(patient, row, cfg, shared),
    }


async def authorized(db: AsyncSession, clinic_id: UUID, cfg: dict) -> bool:
    if not enabled(cfg) or not cfg.get("supervisor_id"):
        return False
    role = await db.scalar(
        select(ClinicMembership.role)
        .join(User, User.id == ClinicMembership.user_id)
        .where(
            ClinicMembership.clinic_id == clinic_id,
            User.id == UUID(cfg["supervisor_id"]),
            User.is_active.is_(True),
        )
    )
    return bool(
        role
        and await has_permission_for(db, clinic_id, role, "admin.clinic.write")
        and await has_permission_for(db, clinic_id, role, "agenda.appointments.write")
    )


def route(clinic_id: UUID, call_id: UUID, step: str) -> str:
    return callback(clinic_id, f"outbound/{call_id}/{step}")


def within_hours(cfg: dict, local: datetime) -> bool:
    return cfg["outbound_start_hour"] <= local.hour < cfg["outbound_end_hour"]


def eligible_time(start: datetime, now: datetime, cfg: dict) -> bool:
    return now < start <= now + timedelta(hours=cfg["outbound_hours_before"])


async def inspect_queue(
    db: AsyncSession, clinic: Clinic, cfg: dict, now: datetime
) -> tuple[dict, list]:
    tz = timezone(clinic)
    local = now.astimezone(tz)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    past = (
        await db.execute(
            select(
                OutboundCall.appointment_id,
                OutboundCall.scheduled_for,
                OutboundCall.phone_key,
                OutboundCall.created_at,
                OutboundCall.state,
            ).where(
                OutboundCall.clinic_id == clinic.id,
                (OutboundCall.created_at >= midnight) | (OutboundCall.scheduled_for > now),
            )
        )
    ).all()
    called = {(r.appointment_id, r.scheduled_for) for r in past}
    today = [r for r in past if r.created_at >= midnight and r.state != "skipped"]
    numbers = {r.phone_key for r in today}
    due = (
        await db.execute(
            select(Appointment, Patient, OutboundConsent)
            .join(Patient, Patient.id == Appointment.patient_id)
            .outerjoin(
                OutboundConsent,
                (OutboundConsent.patient_id == Patient.id)
                & (OutboundConsent.clinic_id == Patient.clinic_id),
            )
            .where(
                Appointment.clinic_id == clinic.id,
                Patient.clinic_id == clinic.id,
                Appointment.status == "scheduled",
                Appointment.start_time > now,
                Appointment.start_time <= now + timedelta(hours=cfg["outbound_hours_before"]),
            )
            .order_by(Appointment.start_time, Appointment.id)
        )
    ).all()
    shared = await _shared(db, clinic.id, {phone(patient)[1:][-9:] for _, patient, _ in due})
    reasons: Counter[str] = Counter()
    ready = []
    for appointment, patient, consent in due:
        reason = _reason(patient, consent, cfg, shared)
        if reason == "ready":
            if (appointment.id, appointment.start_time) in called or consent.phone_key in numbers:
                reason = "already_called"
            else:
                ready.append((appointment, consent))
                numbers.add(consent.phone_key)
        reasons[reason] += 1
    remaining = max(0, cfg["outbound_daily_limit"] - len(today))
    live = within_hours(cfg, local) and bool(remaining) and await authorized(db, clinic.id, cfg)
    return {
        "total": len(due),
        "eligible": len(ready),
        "remaining_today": remaining,
        "calling_now": live,
        "reasons": dict(reasons),
    }, ready


async def claim(db: AsyncSession, clinic_id: UUID, now: datetime) -> list[UUID]:
    # Serialize the clinic's daily quota even with multiple scheduler processes.
    locked = await db.scalar(
        select(ReceptionSettings)
        .filter_by(clinic_id=clinic_id)
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    )
    if not locked:
        return []
    cfg = await read(db, clinic_id)
    if not enabled(cfg):
        return []
    clinic = await db.get(Clinic, clinic_id)
    if not clinic or not within_hours(cfg, now.astimezone(timezone(clinic))):
        return []
    report, ready = await inspect_queue(db, clinic, cfg, now)
    if not report["calling_now"]:
        return []
    ids = []
    for appointment, consent in ready[: min(report["remaining_today"], 5)]:
        call = OutboundCall(
            id=uuid4(),
            clinic_id=clinic_id,
            appointment_id=appointment.id,
            scheduled_for=appointment.start_time,
            patient_id=appointment.patient_id,
            phone_key=consent.phone_key,
            consent_revision=consent.revision,
            config_revision=UUID(cfg["revision"]),
            created_at=now,
            language=cfg["voice_language"],
        )
        db.add(call)
        ids.append(call.id)
    await db.flush()
    return ids


async def matching_consent(
    db: AsyncSession, call: OutboundCall, patient: Patient | None = None
) -> OutboundConsent | None:
    if patient is None:
        patient = await db.scalar(
            select(Patient)
            .filter_by(clinic_id=call.clinic_id, id=call.patient_id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
    if not patient or phone_key(patient) != call.phone_key:
        return None
    consent = await db.get(
        OutboundConsent, (call.clinic_id, patient.id), populate_existing=True, with_for_update=True
    )
    if (
        not consent
        or not consent.enabled
        or consent.revision != call.consent_revision
        or consent.phone_key != call.phone_key
    ):
        return None
    return consent


async def current(db: AsyncSession, call: OutboundCall, cfg: dict, now: datetime):
    if str(call.config_revision) != cfg.get("revision") or not await authorized(
        db, call.clinic_id, cfg
    ):
        return None
    # Lock the appointment and patient before checking number, consent and time.
    query = (
        select(Appointment, Patient)
        .join(Patient, Patient.id == Appointment.patient_id)
        .where(
            Appointment.id == call.appointment_id,
            Appointment.clinic_id == call.clinic_id,
            Appointment.start_time == call.scheduled_for,
            Appointment.status == "scheduled",
            Patient.id == call.patient_id,
            Patient.clinic_id == call.clinic_id,
        )
        # NO KEY UPDATE serializes edits but permits the patient timeline
        # subscriber's foreign-key check in its own transaction.
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    row = (await db.execute(query)).first()
    if not row or not eligible_time(call.scheduled_for, now, cfg):
        return None
    appointment, patient = row
    consent = await matching_consent(db, call, patient)
    if not consent:
        return None
    shared = await _shared(db, call.clinic_id, {phone(patient)[1:][-9:]})
    if _reason(patient, consent, cfg, shared) != "ready":
        return None
    return appointment, patient, consent


async def place(call: OutboundCall, cfg: dict, number: str) -> str:
    account = cfg["twilio_account_sid"]
    url = route(call.clinic_id, call.id, "start")
    if urlsplit(url).scheme != "https" or not re.fullmatch("AC[0-9a-fA-F]{32}", account):
        raise ValueError("invalid_outbound_configuration")
    async with httpx.AsyncClient(timeout=8, follow_redirects=False, trust_env=False) as client:
        response = await client.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{account}/Calls.json",
            auth=(account, cfg["twilio_auth_token"]),
            data={
                "To": number,
                "From": cfg["voice_number"],
                "Url": url,
                "Method": "POST",
                "Timeout": "25",
                "TimeLimit": "180",
                "StatusCallback": route(call.clinic_id, call.id, "status"),
                "StatusCallbackMethod": "POST",
                "StatusCallbackEvent": ["initiated", "ringing", "answered", "completed"],
            },
        )
        response.raise_for_status()
        sid = response.json()["sid"]
        if not CALL_SID.fullmatch(sid):
            raise ValueError("unknown_provider_result")
        return sid


async def send(db: AsyncSession, call_id: UUID, now: datetime) -> None:
    call = await db.get(OutboundCall, call_id, with_for_update=True, populate_existing=True)
    if not call or call.state != "queued":
        return
    clinic = await db.get(Clinic, call.clinic_id)
    cfg = await read(db, call.clinic_id)
    data = await current(db, call, cfg, now)
    if (
        not data
        or not clinic
        or not within_hours(cfg, now.astimezone(timezone(clinic)))
        or now - call.created_at > timedelta(minutes=2)
    ):
        call.state, call.outcome = "skipped", "stale"
        return
    # claim() committed a unique ledger entry before this network operation.
    # Never retry a POST on ambiguity. The signed callback can reconcile a timeout.
    try:
        sid = await place(call, cfg, phone(data[1]))
        call.provider_key = opaque("outbound", sid)
        call.state = "dialing"
    except httpx.HTTPStatusError as exc:
        call.state = "failed" if 400 <= exc.response.status_code < 500 else "unknown"
        if call.state == "failed":
            call.outcome = "failed"
    except Exception as exc:
        logger.warning("Outbound call has unknown result (%s)", type(exc).__name__)
        call.state = "unknown"


async def dispatch() -> None:
    now = datetime.now(UTC)
    async with async_session_maker.begin() as db:
        await db.execute(
            update(OutboundCall)
            .where(
                OutboundCall.state.in_(ACTIVE)
                | ((OutboundCall.state == "unknown") & (OutboundCall.outcome == "pending")),
                OutboundCall.created_at < now - timedelta(minutes=15),
            )
            .values(
                state="unknown",
                outcome=func.coalesce(func.nullif(OutboundCall.outcome, "pending"), "no_response"),
            )
        )
        await db.execute(
            delete(OutboundCall).where(OutboundCall.created_at < now - timedelta(days=90))
        )
        clinics = (await db.scalars(select(ReceptionSettings.clinic_id))).all()
    for clinic_id in clinics:
        try:
            async with async_session_maker.begin() as db:
                ids = await claim(db, clinic_id, datetime.now(UTC))
            for call_id in ids:
                async with async_session_maker.begin() as db:
                    await send(db, call_id, datetime.now(UTC))
        except Exception as exc:
            logger.warning("Outbound reminders postponed (%s)", type(exc).__name__)
