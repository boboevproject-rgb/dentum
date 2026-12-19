"""Encrypted settings, conversation state and delivery deduplication."""

import sqlalchemy as sa

from alembic import op

revision = "ag_0008"
down_revision = "ag_0007"
branch_labels = None
depends_on = None


def _clinic(primary=False):
    return sa.Column(
        "clinic_id",
        sa.Uuid(),
        sa.ForeignKey("clinics.id", ondelete="CASCADE"),
        primary_key=primary,
        nullable=False,
    )


def upgrade() -> None:
    op.create_table(
        "agenda_reception_settings",
        _clinic(True),
        sa.Column("config", sa.Text(), nullable=False),
        sa.Column("revision", sa.Uuid(), nullable=False),
    )
    op.create_table(
        "agenda_reception_threads",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _clinic(),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("peer", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(48), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("clinic_id", "channel", "peer", name="uq_reception_peer"),
    )
    op.create_index(
        "ix_reception_staff", "agenda_reception_threads", ["clinic_id", "status", "updated_at"]
    )
    op.create_table(
        "agenda_reception_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _clinic(),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("event_key", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("clinic_id", "channel", "event_key", name="uq_reception_event"),
    )
    op.create_index(
        "ix_agenda_reception_events_thread_id", "agenda_reception_events", ["thread_id"]
    )
    op.create_index("ix_reception_pending", "agenda_reception_events", ["status", "created_at"])


def downgrade() -> None:
    op.drop_table("agenda_reception_events")
    op.drop_table("agenda_reception_threads")
    op.drop_table("agenda_reception_settings")
