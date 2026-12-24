"""Keep voice conversion counters separate from short-lived encrypted conversations."""

import sqlalchemy as sa

from alembic import op

revision = "ag_0010"
down_revision = "ag_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The random thread ID prevents counting retries, but has no FK: the
    # original conversation and any contact details expire much earlier.
    op.create_table(
        "agenda_reception_call_metrics",
        sa.Column("thread_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "clinic_id", sa.Uuid(), sa.ForeignKey("clinics.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_turn_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("language", sa.String(8), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(48), nullable=False),
        sa.Column("turns", sa.Integer(), nullable=False),
    )
    op.create_index(
        "ix_reception_metric_window", "agenda_reception_call_metrics", ["clinic_id", "started_at"]
    )


def downgrade() -> None:
    op.drop_table("agenda_reception_call_metrics")
