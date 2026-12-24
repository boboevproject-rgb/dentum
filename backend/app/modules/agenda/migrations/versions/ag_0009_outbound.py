"""Opt-in appointment reminders. No existing patient is opted in."""

import sqlalchemy as sa

from alembic import op

revision = "ag_0009"
down_revision = "ag_0008"
branch_labels = None
depends_on = None


def _links(*, primary=False):
    return [
        sa.Column(
            key,
            sa.Uuid(),
            sa.ForeignKey(target, ondelete="CASCADE"),
            primary_key=primary,
            nullable=False,
        )
        for key, target in (("clinic_id", "clinics.id"), ("patient_id", "patients.id"))
    ]


def _common():
    return [
        sa.Column("phone_key", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "agenda_reception_outbound_consents",
        *_links(primary=True),
        *_common(),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("changed_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("revision", sa.Uuid(), nullable=False),
    )
    table = "agenda_reception_outbound_calls"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), primary_key=True),
        *_links(),
        *_common(),
        sa.Column(
            "appointment_id",
            sa.Uuid(),
            sa.ForeignKey("appointments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consent_revision", sa.Uuid(), nullable=False),
        sa.Column("config_revision", sa.Uuid(), nullable=False),
        sa.Column("language", sa.String(10), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("duration_seconds", sa.Integer()),
        sa.Column("provider_key", sa.String(64), unique=True),
        sa.Column("turn", sa.String(32), nullable=False),
        sa.Column("stage", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.UniqueConstraint("appointment_id", "scheduled_for", name="uq_reception_outbound_slot"),
    )
    op.create_index("ix_reception_outbound_clinic", table, ["clinic_id", "created_at"])
    op.create_index("ix_reception_outbound_pending", table, ["state", "created_at"])


def downgrade() -> None:
    op.drop_table("agenda_reception_outbound_calls")
    op.drop_table("agenda_reception_outbound_consents")
