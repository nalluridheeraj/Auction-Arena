"""Persist private bot bidding plans for new solo games."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("auction_lots", sa.Column("bot_intents", JSONB(none_as_null=True)))


def downgrade() -> None:
    op.drop_column("auction_lots", "bot_intents")
