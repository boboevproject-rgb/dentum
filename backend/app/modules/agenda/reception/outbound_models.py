"""Outbound reminder permissions and an at-most-once call ledger."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


class OutboundConsent(Base, TimestampMixin):
    __tablename__ = "agenda_reception_outbound_consents"
    clinic_id: Mapped[UUID] = mapped_column(
        ForeignKey("clinics.id", ondelete="CASCADE"), primary_key=True
    )
    patient_id: Mapped[UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"), primary_key=True
    )
    phone_key: Mapped[str] = mapped_column(String(64))
    enabled: Mapped[bool] = mapped_column(Boolean)
    changed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    revision: Mapped[UUID] = mapped_column(default=uuid4)


class OutboundCall(Base, TimestampMixin):
    __tablename__ = "agenda_reception_outbound_calls"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    clinic_id: Mapped[UUID] = mapped_column(ForeignKey("clinics.id", ondelete="CASCADE"))
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"))
    appointment_id: Mapped[UUID] = mapped_column(ForeignKey("appointments.id", ondelete="CASCADE"))
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    phone_key: Mapped[str] = mapped_column(String(64))
    consent_revision: Mapped[UUID]
    config_revision: Mapped[UUID]
    language: Mapped[str] = mapped_column(String(10))
    state: Mapped[str] = mapped_column(String(16), default="queued")
    outcome: Mapped[str] = mapped_column(String(16), default="pending")
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    provider_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    turn: Mapped[str] = mapped_column(String(32), default="")
    stage: Mapped[str] = mapped_column(String(16), default="start")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (
        UniqueConstraint("appointment_id", "scheduled_for", name="uq_reception_outbound_slot"),
        Index("ix_reception_outbound_clinic", "clinic_id", "created_at"),
        Index("ix_reception_outbound_pending", "state", "created_at"),
    )
