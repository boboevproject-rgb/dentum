"""Remember the previous values of corrected diagnoses for historical charts."""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "odo_0003"
down_revision: str | None = "odo_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "odontogram_history",
        sa.Column("diagnosis_before", postgresql.JSONB(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("odontogram_history", "diagnosis_before")
