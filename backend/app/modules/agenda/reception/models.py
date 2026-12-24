"""Encrypted pending work and short-lived conversations, isolated by clinic."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ReceptionSettings(Base):
    __tablename__ = "agenda_reception_settings"
    clinic_id: Mapped[UUID] = mapped_column(
        ForeignKey("clinics.id", ondelete="CASCADE"), primary_key=True
    )
    config: Mapped[str] = mapped_column(Text)
    revision: Mapped[UUID] = mapped_column(default=uuid4)


class ReceptionCallMetric(Base):
    """One row per inbound call. No phone, audio, transcript or patient ID."""

    __tablename__ = "agenda_reception_call_metrics"
    thread_id: Mapped[UUID] = mapped_column(primary_key=True)
    clinic_id: Mapped[UUID] = mapped_column(ForeignKey("clinics.id", ondelete="CASCADE"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_turn_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    language: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(48), default="")
    turns: Mapped[int] = mapped_column(Integer)
    __table_args__ = (Index("ix_reception_metric_window", "clinic_id", "started_at"),)


class ReceptionThread(Base):
    __tablename__ = "agenda_reception_threads"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    clinic_id: Mapped[UUID] = mapped_column(ForeignKey("clinics.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(String(16))
    peer: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="active")
    reason: Mapped[str] = mapped_column(String(48), default="")
    payload: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("clinic_id", "channel", "peer", name="uq_reception_peer"),
        Index("ix_reception_staff", "clinic_id", "status", "updated_at"),
    )


class ReceptionEvent(Base):
    __tablename__ = "agenda_reception_events"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    clinic_id: Mapped[UUID] = mapped_column(ForeignKey("clinics.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(String(16))
    thread_id: Mapped[UUID] = mapped_column(index=True)
    event_key: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    payload: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("clinic_id", "channel", "event_key", name="uq_reception_event"),
        Index("ix_reception_pending", "status", "created_at"),
    )
