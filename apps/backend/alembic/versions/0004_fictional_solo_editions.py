"""Seed two immutable fictional solo editions."""

import json
from pathlib import Path

import sqlalchemy as sa

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def payload():
    return json.loads(
        Path(__file__).with_name("solo_editions_v1.json").read_text(encoding="utf-8")
    )


def upgrade() -> None:
    data = payload()
    editions = sa.table(
        "editions",
        *(sa.column(name) for name in data["editions"][0]),
        sa.column("athlete"),
        sa.column("role"),
    )
    athletes = sa.table(
        "edition_athletes",
        sa.column("edition_id"),
        sa.column("position"),
        sa.column("name"),
        sa.column("role"),
        sa.column("reserve"),
        sa.column("rating"),
    )
    for rules in data["editions"]:
        pool = data["pools"][rules["dataset_id"]]
        op.bulk_insert(
            editions, [{**rules, "athlete": pool[0]["name"], "role": pool[0]["role"]}]
        )
        op.bulk_insert(
            athletes,
            [
                {**player, "edition_id": rules["id"], "position": position}
                for position, player in enumerate(pool, 1)
            ],
        )


def downgrade() -> None:
    op.execute(
        "DELETE FROM edition_athletes WHERE edition_id IN ('solo-classic-v1', 'solo-sprint-v1')"
    )
    op.execute("DELETE FROM editions WHERE id IN ('solo-classic-v1', 'solo-sprint-v1')")
