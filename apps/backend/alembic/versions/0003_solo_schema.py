"""Extend the foundation schema for versioned solo rounds."""

import sqlalchemy as sa

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "editions",
        sa.Column("mode", sa.String, nullable=False, server_default="multiplayer"),
    )
    op.add_column(
        "editions",
        sa.Column(
            "ruleset_id", sa.String, nullable=False, server_default="practice-rules-v1"
        ),
    )
    op.add_column(
        "editions",
        sa.Column(
            "dataset_id", sa.String, nullable=False, server_default="practice-data-v1"
        ),
    )
    op.add_column(
        "editions",
        sa.Column("min_roster", sa.Integer, nullable=False, server_default="0"),
    )
    op.add_column(
        "editions",
        sa.Column("max_roster", sa.Integer, nullable=False, server_default="1"),
    )
    op.add_column(
        "editions",
        sa.Column("role_limit", sa.Integer, nullable=False, server_default="1"),
    )
    op.create_check_constraint(
        op.f("ck_editions_mode"), "editions", "mode IN ('multiplayer', 'solo')"
    )
    op.create_check_constraint(
        op.f("ck_editions_roster_policy"),
        "editions",
        "min_roster >= 0 AND max_roster >= GREATEST(min_roster, 1) AND role_limit BETWEEN 1 AND max_roster",
    )
    op.create_table(
        "edition_athletes",
        sa.Column("edition_id", sa.String, nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("role", sa.String, nullable=False),
        sa.Column("reserve", sa.BigInteger, nullable=False),
        sa.Column("rating", sa.Integer, nullable=False),
        sa.PrimaryKeyConstraint(
            "edition_id", "position", name=op.f("pk_edition_athletes")
        ),
        sa.ForeignKeyConstraint(
            ["edition_id"],
            ["editions.id"],
            name=op.f("fk_edition_athletes_edition_id_editions"),
        ),
        sa.CheckConstraint(
            "position > 0 AND reserve > 0 AND rating BETWEEN 0 AND 100",
            name=op.f("ck_edition_athletes_player"),
        ),
    )
    op.add_column("rooms", sa.Column("bot_seed", sa.BigInteger))
    op.add_column("rooms", sa.Column("next_lot_at", sa.DateTime(timezone=True)))
    op.create_index(
        "ix_rooms_next_lot",
        "rooms",
        ["next_lot_at"],
        postgresql_where=sa.text("next_lot_at IS NOT NULL"),
    )
    op.add_column("room_seats", sa.Column("bot_profile", sa.String))
    op.alter_column("room_seats", "account_id", existing_type=sa.Uuid(), nullable=True)
    op.create_check_constraint(
        op.f("ck_room_seats_controller"),
        "room_seats",
        "(account_id IS NULL) <> (bot_profile IS NULL)",
    )
    op.add_column(
        "auction_lots",
        sa.Column("position", sa.Integer, nullable=False, server_default="1"),
    )
    op.add_column("auction_lots", sa.Column("bot_due_at", sa.DateTime(timezone=True)))
    op.drop_constraint("uq_auction_lots_room_id", "auction_lots", type_="unique")
    op.create_unique_constraint(
        op.f("uq_auction_lots_room_id"), "auction_lots", ["room_id", "position"]
    )
    op.create_check_constraint(
        op.f("ck_auction_lots_position"), "auction_lots", "position > 0"
    )
    op.create_index(
        "ix_auction_lots_one_open",
        "auction_lots",
        ["room_id"],
        unique=True,
        postgresql_where=sa.text("closed_at IS NULL"),
    )
    op.create_index(
        "ix_auction_lots_bot_due",
        "auction_lots",
        ["bot_due_at"],
        postgresql_where=sa.text("bot_due_at IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_auction_lots_bot_due", table_name="auction_lots")
    op.drop_index("ix_auction_lots_one_open", table_name="auction_lots")
    op.drop_constraint(op.f("ck_auction_lots_position"), "auction_lots", type_="check")
    op.drop_constraint("uq_auction_lots_room_id", "auction_lots", type_="unique")
    op.create_unique_constraint(
        op.f("uq_auction_lots_room_id"), "auction_lots", ["room_id"]
    )
    op.drop_column("auction_lots", "bot_due_at")
    op.drop_column("auction_lots", "position")
    op.drop_constraint(op.f("ck_room_seats_controller"), "room_seats", type_="check")
    op.alter_column("room_seats", "account_id", existing_type=sa.Uuid(), nullable=False)
    op.drop_column("room_seats", "bot_profile")
    op.drop_index("ix_rooms_next_lot", table_name="rooms")
    op.drop_column("rooms", "next_lot_at")
    op.drop_column("rooms", "bot_seed")
    op.drop_table("edition_athletes")
    op.drop_constraint(op.f("ck_editions_roster_policy"), "editions", type_="check")
    op.drop_constraint(op.f("ck_editions_mode"), "editions", type_="check")
    for column in (
        "role_limit",
        "max_roster",
        "min_roster",
        "dataset_id",
        "ruleset_id",
        "mode",
    ):
        op.drop_column("editions", column)
