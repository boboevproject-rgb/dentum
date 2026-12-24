"""Clinic-owned, disabled-by-default channels. Never serialize secrets back to clients."""

import hashlib
import hmac
import json
import re
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth.dependencies import ClinicContext
from app.core.auth.models import Clinic, ClinicMembership, User
from app.core.email.encryption import decrypt_password, encrypt_password
from app.core.plugins.registry import module_registry
from app.modules.agenda.models import Cabinet

from .models import ReceptionSettings

CHANNELS = ("whatsapp", "instagram", "voice")
KEYS = {
    "whatsapp": ("wa_token", "wa_app_secret", "wa_verify_token"),
    "instagram": ("ig_token", "ig_app_secret", "ig_verify_token"),
    "voice": ("twilio_auth_token",),
}
SECRETS = {
    "openai_api_key",
    "elevenlabs_api_key",
    *(key for fields in KEYS.values() for key in fields),
}
PHONE = re.compile(r"\+[1-9][0-9]{6,14}")


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    enabled: bool = False
    whatsapp_enabled: bool = False
    instagram_enabled: bool = False
    voice_enabled: bool = False
    booking_enabled: bool = False
    llm_enabled: bool = False
    transcribe_enabled: bool = False
    greeting: str = Field(default="", max_length=450)
    clinic_info: str = Field(default="", max_length=6000)
    professional_id: UUID | None = None
    cabinet_id: UUID | None = None
    slot_minutes: Literal[15, 30, 45, 60] = 30
    horizon_days: int = Field(default=7, ge=1, le=30)
    openai_model: str = Field(default="gpt-4o-mini", max_length=90, pattern=r"^[a-zA-Z0-9_.:-]*$")
    wa_phone_id: str = Field(default="", pattern=r"^[0-9]{0,32}$")
    ig_account_id: str = Field(default="", pattern=r"^[0-9]{0,32}$")
    meta_version: str = Field(default="v24.0", pattern=r"^v[0-9]{1,3}\.0$")
    twilio_account_sid: str = Field(default="", max_length=64)
    voice_number: str = Field(default="", max_length=32)
    handoff_number: str = Field(default="", max_length=32)
    voice_language: Literal["ru-RU", "en-US", "tg-TJ"] = "ru-RU"
    voice_provider: Literal["twilio", "elevenlabs"] = "twilio"
    elevenlabs_voice_id: str = Field(default="", max_length=64, pattern=r"^[a-zA-Z0-9_-]*$")
    outbound_enabled: StrictBool = False
    outbound_hours_before: int = Field(default=24, ge=1, le=72)
    outbound_start_hour: int = Field(default=9, ge=8, le=19)
    outbound_end_hour: int = Field(default=18, ge=9, le=20)
    outbound_daily_limit: int = Field(default=20, ge=1, le=200)


def pack(data: dict) -> str:
    return encrypt_password(json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def unpack(data: str) -> dict:
    if not data:
        return {}
    raw = decrypt_password(data)
    if not raw:
        raise HTTPException(503, "reception_configuration_unavailable")
    return json.loads(raw)


def opaque(*values: object) -> str:
    return hmac.new(
        settings.SECRET_KEY.encode(), json.dumps([str(x) for x in values]).encode(), hashlib.sha256
    ).hexdigest()


def callback(clinic_id: UUID, channel: str) -> str:
    return f"{settings.PUBLIC_URL.rstrip('/')}/api/v1/agenda/reception/hooks/{clinic_id}/{channel}"


async def read(db: AsyncSession, clinic_id: UUID) -> dict:
    row = await db.get(ReceptionSettings, clinic_id)
    if row is None:
        return Options().model_dump(mode="json")
    return {
        **Options().model_dump(mode="json"),
        **unpack(row.config),
        "revision": str(row.revision),
    }


async def choices(db: AsyncSession, clinic_id: UUID) -> dict:
    doctors = await db.scalars(
        select(User)
        .join(ClinicMembership, ClinicMembership.user_id == User.id)
        .where(
            ClinicMembership.clinic_id == clinic_id,
            ClinicMembership.is_professional.is_(True),
            User.is_active.is_(True),
        )
        .order_by(User.last_name, User.id)
    )
    rooms = await db.scalars(
        select(Cabinet)
        .where(Cabinet.clinic_id == clinic_id, Cabinet.is_active.is_(True))
        .order_by(Cabinet.display_order, Cabinet.id)
    )
    return {
        "professionals": [{"id": str(d.id), "name": d.full_name} for d in doctors],
        "cabinets": [{"id": str(r.id), "name": r.name} for r in rooms],
        "schedules_active": module_registry.is_active("schedules"),
        "timezone": await db.scalar(select(Clinic.timezone).where(Clinic.id == clinic_id)),
    }


def public(config: dict, clinic_id: UUID, available: dict) -> dict:
    return {
        **{k: config.get(k) for k in Options.model_fields},
        "revision": config.get("revision"),
        "configured": {k: bool(config.get(k)) for k in sorted(SECRETS)},
        "callback_urls": {ch: callback(clinic_id, ch) for ch in CHANNELS},
        **available,
    }


def validate(data: dict, available: dict) -> None:
    if data["outbound_enabled"] and data["outbound_start_hour"] >= data["outbound_end_hour"]:
        raise HTTPException(422, "invalid_outbound_window")
    if data["llm_enabled"] and not (data["openai_api_key"] and data["openai_model"]):
        raise HTTPException(422, "ai_not_configured")
    if data["transcribe_enabled"] and not data["openai_api_key"]:
        raise HTTPException(422, "transcription_not_configured")
    if not data["enabled"]:
        return
    if data["booking_enabled"]:
        if not available["schedules_active"] or data["professional_id"] not in {
            item["id"] for item in available["professionals"]
        }:
            raise HTTPException(422, "professional_not_available")
        if not available["cabinets"] or (
            data["cabinet_id"]
            and data["cabinet_id"] not in {item["id"] for item in available["cabinets"]}
        ):
            raise HTTPException(422, "cabinet_not_available")
    for channel, fields in KEYS.items():
        if not data[channel + "_enabled"]:
            continue
        account = {
            "whatsapp": "wa_phone_id",
            "instagram": "ig_account_id",
            "voice": "twilio_account_sid",
        }[channel]
        if not all(data[k] for k in (*fields, account)):
            raise HTTPException(422, channel + "_not_configured")
    if data["voice_enabled"]:
        if data["voice_language"] == "tg-TJ" and data["voice_provider"] != "elevenlabs":
            raise HTTPException(422, "natural_voice_required")
        if data["voice_provider"] == "elevenlabs" and not (
            data["elevenlabs_api_key"] and len(data["elevenlabs_voice_id"]) >= 8
        ):
            raise HTTPException(422, "natural_voice_not_configured")
        target = data["handoff_number"]
        if (
            not PHONE.fullmatch(data["voice_number"])
            or not re.fullmatch(r"AC[a-fA-F0-9]{32}", data["twilio_account_sid"])
            or target
            and (not PHONE.fullmatch(target) or target == data["voice_number"])
        ):
            raise HTTPException(422, "invalid_voice_route")


async def save(db: AsyncSession, ctx: ClinicContext, changes: dict) -> dict:
    # Never include a submitted value, even in a validation error.
    old = await read(db, ctx.clinic_id)
    # An older open tab must not restart calls after another administrator
    # has stopped them. Preserve partial updates from older API clients.
    revision = old.get("revision")
    if changes.get("revision", revision) != revision:
        raise HTTPException(409, "reception_settings_changed")
    try:
        options = Options.model_validate(
            {
                **{k: old[k] for k in Options.model_fields},
                **{k: v for k, v in changes.items() if k not in SECRETS and k != "revision"},
            }
        )
    except ValidationError:
        raise HTTPException(422, "invalid_reception_settings") from None
    data = options.model_dump(mode="json")
    # A master stop also disarms paid outbound calls. Re-enabling reception
    # must never resume an old campaign without an explicit opt-in.
    if not data["enabled"] or not data["voice_enabled"]:
        data["outbound_enabled"] = False
    for key in SECRETS:
        value = changes.get(key, old.get(key, ""))
        if not isinstance(value, str) or not re.fullmatch(r"[!-~]{0,4096}", value.strip()):
            raise HTTPException(422, "invalid_secret")
        data[key] = value.strip()
    data["supervisor_id"] = str(ctx.user_id)
    available = await choices(db, ctx.clinic_id)
    validate(data, available)
    values = {"config": pack(data), "revision": uuid4()}
    statement = insert(ReceptionSettings).values(clinic_id=ctx.clinic_id, **values)
    if revision:
        statement = statement.on_conflict_do_update(
            index_elements=["clinic_id"],
            set_=values,
            where=ReceptionSettings.revision == UUID(revision),
        )
    else:
        statement = statement.on_conflict_do_nothing(index_elements=["clinic_id"])
    saved = await db.scalar(statement.returning(ReceptionSettings.revision))
    if saved is None:
        raise HTTPException(409, "reception_settings_changed")
    return public({**data, "revision": str(saved)}, ctx.clinic_id, available)
