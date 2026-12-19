"""Read-only slot search and deterministic, transactional booking for reception."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.models import Clinic, ClinicMembership, User
from app.core.auth.rbac import has_permission_for
from app.core.plugins.registry import module_registry
from app.modules.agenda.models import Appointment, Cabinet
from app.modules.agenda.service import AppointmentService
from app.modules.patients.models import Patient
from app.modules.patients.service import PatientService


class NeedsStaffError(Exception):
    """A reason code only. Do not echo database errors or patient information."""


def _id(value: object) -> UUID:
    try:
        return UUID(str(value))
    except ValueError:
        raise NeedsStaffError("unavailable") from None


def timezone(clinic: Clinic) -> ZoneInfo:
    try:
        return ZoneInfo(clinic.timezone)
    except (ZoneInfoNotFoundError, TypeError, ValueError):
        raise NeedsStaffError("unavailable") from None


async def can_book(db: AsyncSession, clinic_id: UUID, config: dict) -> bool:
    """An inactive or demoted supervisor cannot authorize automated scheduling."""
    if not config.get("booking_enabled") or not config.get("supervisor_id"):
        return False
    role = await db.scalar(
        select(ClinicMembership.role)
        .join(User, User.id == ClinicMembership.user_id)
        .where(
            ClinicMembership.clinic_id == clinic_id,
            ClinicMembership.user_id == _id(config["supervisor_id"]),
            User.is_active.is_(True),
        )
    )
    if not role:
        return False
    for permission in ("admin.clinic.write", "agenda.appointments.write", "patients.write"):
        if not await has_permission_for(db, clinic_id, role, permission):
            return False
    return True


async def offers(
    db: AsyncSession,
    clinic: Clinic,
    config: dict,
    now: datetime,
    *,
    day: date | None = None,
    after: datetime | None = None,
    selected: dict | None = None,
) -> list[dict]:
    """The candidate must fit entirely in a professional's open shift and a free chair."""
    if not await can_book(db, clinic.id, config):
        raise NeedsStaffError("booking_disabled")
    schedules = module_registry.get("schedules")
    if not module_registry.is_active("schedules") or not schedules:
        raise NeedsStaffError("unavailable")
    tz = timezone(clinic)
    today = now.astimezone(tz).date()
    through = today + timedelta(days=min(max(1, int(config["horizon_days"])), 60) - 1)
    if day and not today <= day <= through:
        return []
    duration = timedelta(minutes=int(config["slot_minutes"]))
    if not timedelta(minutes=5) <= duration <= timedelta(hours=8):
        raise NeedsStaffError("unavailable")

    doctor_id = _id(config.get("professional_id"))
    doctor = await db.scalar(
        select(ClinicMembership.id)
        .join(User, User.id == ClinicMembership.user_id)
        .where(
            ClinicMembership.clinic_id == clinic.id,
            ClinicMembership.user_id == doctor_id,
            ClinicMembership.is_professional.is_(True),
            User.is_active.is_(True),
        )
    )
    if not doctor:
        raise NeedsStaffError("unavailable")
    rooms = select(Cabinet.id).where(Cabinet.clinic_id == clinic.id, Cabinet.is_active.is_(True))
    if config.get("cabinet_id"):
        rooms = rooms.where(Cabinet.id == _id(config["cabinet_id"]))
    if selected:
        rooms = rooms.where(Cabinet.id == _id(selected["room"]))
    cabinets = (await db.scalars(rooms.order_by(Cabinet.display_order, Cabinet.id))).all()
    if not cabinets:
        raise NeedsStaffError("unavailable")
    zone, ranges = await schedules.availability(
        db, clinic.id, day or today, day or through, doctor_id
    )
    if zone != tz.key:
        raise NeedsStaffError("unavailable")
    windows = [(r.start, r.end) for r in ranges if r.state == "open"]
    if not windows:
        return []
    rows = await db.execute(
        select(
            Appointment.start_time,
            Appointment.end_time,
            Appointment.professional_id,
            Appointment.cabinet_id,
        ).where(
            Appointment.clinic_id == clinic.id,
            Appointment.status != "cancelled",
            Appointment.start_time < windows[-1][1],
            Appointment.end_time > windows[0][0],
            or_(Appointment.professional_id == doctor_id, Appointment.cabinet_id.in_(cabinets)),
        )
    )
    busy = rows.all()
    choices = []
    for start, end in windows:
        cursor = start.astimezone(UTC)
        while cursor + duration <= end.astimezone(UTC):
            instant, cursor = cursor, cursor + duration
            if instant <= now or (after and instant <= after):
                continue
            local = instant.astimezone(tz)
            # Ambiguous fall-back times and visits straddling a DST transition
            # cannot be communicated unambiguously by phone.
            if (
                local.replace(fold=0).utcoffset() != local.replace(fold=1).utcoffset()
                or local.utcoffset() != cursor.astimezone(tz).utcoffset()
            ):
                continue
            if selected and instant.isoformat() != selected["start"]:
                continue
            occupied = [r for r in busy if r.start_time < cursor and r.end_time > instant]
            if any(r.professional_id == doctor_id for r in occupied):
                continue
            unavailable = {r.cabinet_id for r in occupied}
            room = next((r for r in cabinets if r not in unavailable), None)
            if room is None:
                continue
            slot = {
                "start": instant.isoformat(),
                "end": cursor.isoformat(),
                "zone": tz.key,
                "room": str(room),
                "doctor": str(doctor_id),
                "clinic": str(clinic.id),
            }
            if not selected or selected == slot:
                choices.append(slot)
            if len(choices) == 3:
                return choices
    return choices


async def _patient(
    db: AsyncSession,
    clinic_id: UUID,
    full_name: str,
    phone: str,
    language: str,
    start: datetime,
    end: datetime,
) -> Patient:
    # Shared family phones and recycled numbers must never be silently
    # assigned to an existing chart. Match the supplied name as well.
    digits = phone[1:]
    cleaned = func.regexp_replace(Patient.phone, r"[^0-9]", "", "g")
    matches = (
        await db.scalars(
            select(Patient)
            .where(
                Patient.clinic_id == clinic_id,
                Patient.phone.is_not(None),
                cleaned.endswith(digits[-9:]),
            )
            .limit(2)
        )
    ).all()
    if not matches:
        first, last = full_name.split(" ", 1)
        return await PatientService.create_patient(
            db,
            clinic_id,
            {
                "first_name": first,
                "last_name": last,
                "phone": phone,
                "preferred_language": language,
                # A request to book a visit is not consent for automated outreach.
                "do_not_contact": True,
            },
        )
    patient = matches[0]
    if (
        len(matches) != 1
        or patient.status != "active"
        or re.sub(r"[^0-9]", "", patient.phone or "") != digits
        or patient.full_name.casefold() != full_name.casefold()
    ):
        raise NeedsStaffError("identity_review")
    duplicate = await db.scalar(
        select(Appointment.id)
        .where(
            Appointment.clinic_id == clinic_id,
            Appointment.patient_id == patient.id,
            Appointment.status.in_(("scheduled", "confirmed", "checked_in", "in_treatment")),
            Appointment.start_time < end,
            Appointment.end_time > start,
        )
        .limit(1)
    )
    if duplicate:
        raise NeedsStaffError("booking_review")
    return patient


async def reserve(db: AsyncSession, clinic: Clinic, config: dict, state: dict) -> str | None:
    """Serialize the final check across channels and conversations, then use the normal services.

    A savepoint keeps patient, appointment, event history and outbox atomic. The caller owns
    the outer transaction and persists the inbound event and reply together with the booking.
    """
    selected = state["selected"]
    supervisor = _id(config.get("supervisor_id"))
    start = datetime.fromisoformat(selected["start"])
    end = datetime.fromisoformat(selected["end"])
    try:
        async with db.begin_nested():
            # FOR NO KEY UPDATE serializes automated bookings without blocking
            # concurrent inbound messages that reference the clinic by FK.
            await db.execute(
                select(Clinic.id).where(Clinic.id == clinic.id).with_for_update(key_share=True)
            )
            now = datetime.now(UTC)
            if state["expires"] <= now.timestamp():
                return None
            fresh = await offers(
                db,
                clinic,
                config,
                now,
                day=start.astimezone(timezone(clinic)).date(),
                selected=selected,
            )
            if not fresh:
                return None
            patient = await _patient(
                db, clinic.id, state["name"], state["phone"], state["lang"], start, end
            )
            appointment = await AppointmentService.create_appointment(
                db,
                clinic.id,
                {
                    "professional_id": _id(selected["doctor"]),
                    "cabinet_id": _id(selected["room"]),
                    "patient_id": patient.id,
                    "start_time": start,
                    "end_time": end,
                    "treatment_type": "Консультация" if state["lang"] == "ru" else "Consultation",
                },
                created_by=supervisor,
            )
            return str(appointment.id)
    except (IntegrityError, ValueError):
        raise NeedsStaffError("booking_review") from None
