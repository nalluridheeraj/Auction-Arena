"""Separate discoverable IPL lobbies from solo and invite-only rooms."""

import sqlalchemy as sa

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "rooms",
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_check_constraint(
        op.f("ck_rooms_exclusive_access"), "rooms", "NOT is_public OR join_code IS NULL"
    )


def downgrade():
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM rooms WHERE is_public)")
    ):
        raise RuntimeError("Public IPL rooms require their access flag.")
    op.drop_constraint(op.f("ck_rooms_exclusive_access"), "rooms", type_="check")
    op.drop_column("rooms", "is_public")
