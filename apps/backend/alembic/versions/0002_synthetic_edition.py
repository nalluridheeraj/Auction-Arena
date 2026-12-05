"""Create the fictional practice edition."""

import sqlalchemy as sa

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    editions = sa.table(
        "editions",
        sa.column("id", sa.String),
        sa.column("label", sa.String),
        sa.column("athlete", sa.String),
        sa.column("role", sa.String),
        sa.column("budget", sa.BigInteger),
        sa.column("reserve", sa.BigInteger),
        sa.column("increment", sa.BigInteger),
        sa.column("duration_seconds", sa.Integer),
        sa.column("capacity", sa.Integer),
    )
    op.bulk_insert(
        editions,
        [
            {
                "id": "practice-v1",
                "label": "Practice edition",
                "athlete": "Rowan Mercer",
                "role": "All-rounder",
                "budget": 1000,
                "reserve": 120,
                "increment": 20,
                "duration_seconds": 45,
                "capacity": 2,
            }
        ],
    )


def downgrade() -> None:
    op.execute("DELETE FROM editions WHERE id = 'practice-v1'")
