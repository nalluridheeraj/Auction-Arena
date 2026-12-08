"""Add unique private room invite codes."""

import sqlalchemy as sa

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("rooms", sa.Column("join_code", sa.String(8)))
    op.create_unique_constraint("uq_rooms_join_code", "rooms", ["join_code"])


def downgrade():
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM rooms WHERE join_code IS NOT NULL)")
    ):
        raise RuntimeError("Private rooms require their invite codes.")
    op.drop_constraint("uq_rooms_join_code", "rooms", type_="unique")
    op.drop_column("rooms", "join_code")
