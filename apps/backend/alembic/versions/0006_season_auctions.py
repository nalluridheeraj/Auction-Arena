"""Pin imported season data, franchise seats and nomination order."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("editions", sa.Column("season", JSONB()))
    op.add_column("rooms", sa.Column("schedule", JSONB()))
    op.add_column("room_seats", sa.Column("team_code", sa.String()))
    op.create_unique_constraint("uq_room_team", "room_seats", ["room_id", "team_code"])
    op.add_column("auction_lots", sa.Column("player_position", sa.Integer()))


def downgrade():
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM editions WHERE season IS NOT NULL)")
    ):
        raise RuntimeError("Imported seasons require the season schema.")
    op.drop_column("auction_lots", "player_position")
    op.drop_constraint("uq_room_team", "room_seats", type_="unique")
    op.drop_column("room_seats", "team_code")
    op.drop_column("rooms", "schedule")
    op.drop_column("editions", "season")
