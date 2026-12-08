from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
        }
    )


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (UniqueConstraint("provider", "subject"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    provider: Mapped[str]
    subject: Mapped[str]
    display_name: Mapped[str]


class UserSession(Base):
    __tablename__ = "sessions"

    token_digest: Mapped[str] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE")
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class OAuthAttempt(Base):
    __tablename__ = "oauth_attempts"

    state_digest: Mapped[str] = mapped_column(primary_key=True)
    verifier: Mapped[str]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Edition(Base):
    __tablename__ = "editions"
    __table_args__ = (
        CheckConstraint(
            "reserve > 0 AND increment > 0 AND budget >= reserve", name="price"
        ),
        CheckConstraint(
            "duration_seconds > 0 AND capacity BETWEEN 1 AND 10", name="limits"
        ),
        CheckConstraint("mode IN ('multiplayer', 'solo')", name="mode"),
        CheckConstraint(
            "min_roster >= 0 AND max_roster >= GREATEST(min_roster, 1) "
            "AND role_limit BETWEEN 1 AND max_roster",
            name="roster_policy",
        ),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    label: Mapped[str]
    athlete: Mapped[str]
    role: Mapped[str]
    budget: Mapped[int] = mapped_column(BigInteger)
    reserve: Mapped[int] = mapped_column(BigInteger)
    increment: Mapped[int] = mapped_column(BigInteger)
    duration_seconds: Mapped[int]
    capacity: Mapped[int]
    mode: Mapped[str] = mapped_column(server_default="multiplayer")
    ruleset_id: Mapped[str] = mapped_column(server_default="practice-rules-v1")
    dataset_id: Mapped[str] = mapped_column(server_default="practice-data-v1")
    min_roster: Mapped[int] = mapped_column(server_default="0")
    max_roster: Mapped[int] = mapped_column(server_default="1")
    role_limit: Mapped[int] = mapped_column(server_default="1")
    season: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True), deferred=True)


class Athlete(Base):
    __tablename__ = "edition_athletes"
    __table_args__ = (
        CheckConstraint(
            "position > 0 AND reserve > 0 AND rating BETWEEN 0 AND 100", name="player"
        ),
    )

    edition_id: Mapped[str] = mapped_column(ForeignKey("editions.id"), primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    role: Mapped[str]
    reserve: Mapped[int] = mapped_column(BigInteger)
    rating: Mapped[int]


class Room(Base):
    __tablename__ = "rooms"
    __table_args__ = (
        CheckConstraint("state IN ('LOBBY', 'ACTIVE', 'COMPLETE')", name="state"),
        CheckConstraint("last_seq >= 0", name="seq"),
        Index("ix_rooms_state_id", "state", "id"),
        UniqueConstraint("join_code", name="uq_rooms_join_code"),
        CheckConstraint("NOT is_public OR join_code IS NULL", name="exclusive_access"),
        Index(
            "ix_rooms_next_lot",
            "next_lot_at",
            postgresql_where=text("next_lot_at IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    edition_id: Mapped[str] = mapped_column(ForeignKey("editions.id"))
    host_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"))
    state: Mapped[str]
    last_seq: Mapped[int] = mapped_column(BigInteger, default=0)
    bot_seed: Mapped[int | None] = mapped_column(BigInteger)
    join_code: Mapped[str | None] = mapped_column(String(8))
    is_public: Mapped[bool] = mapped_column(server_default=text("false"))
    schedule: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    next_lot_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Seat(Base):
    __tablename__ = "room_seats"
    __table_args__ = (
        UniqueConstraint("room_id", "account_id"),
        UniqueConstraint("room_id", "team_code", name="uq_room_team"),
        CheckConstraint("remaining_budget >= 0", name="budget"),
        CheckConstraint("seat_no BETWEEN 1 AND 10", name="seat_no"),
        CheckConstraint(
            "(account_id IS NULL) <> (bot_profile IS NULL)", name="controller"
        ),
    )

    room_id: Mapped[UUID] = mapped_column(ForeignKey("rooms.id"), primary_key=True)
    seat_no: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[UUID | None] = mapped_column(ForeignKey("accounts.id"))
    bot_profile: Mapped[str | None]
    team_code: Mapped[str | None]
    remaining_budget: Mapped[int] = mapped_column(BigInteger)


class Lot(Base):
    __tablename__ = "auction_lots"
    __table_args__ = (
        ForeignKeyConstraint(
            ["room_id", "leader_seat_no"], ["room_seats.room_id", "room_seats.seat_no"]
        ),
        CheckConstraint(
            "(leader_seat_no IS NULL AND leader_amount IS NULL) OR "
            "(leader_seat_no IS NOT NULL AND leader_amount IS NOT NULL AND leader_amount > 0)",
            name="leader",
        ),
        Index(
            "ix_auction_lots_due",
            "deadline",
            postgresql_where=text("closed_at IS NULL"),
        ),
        UniqueConstraint("room_id", "position"),
        Index(
            "ix_auction_lots_one_open",
            "room_id",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
        Index(
            "ix_auction_lots_bot_due",
            "bot_due_at",
            postgresql_where=text("bot_due_at IS NOT NULL"),
        ),
        CheckConstraint("position > 0", name="position"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    room_id: Mapped[UUID] = mapped_column(ForeignKey("rooms.id"))
    position: Mapped[int] = mapped_column(server_default="1")
    player_position: Mapped[int | None]
    bot_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    bot_intents: Mapped[list[dict] | None] = mapped_column(JSONB(none_as_null=True))
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    leader_seat_no: Mapped[int | None]
    leader_amount: Mapped[int | None] = mapped_column(BigInteger)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RoomEvent(Base):
    __tablename__ = "room_events"

    room_id: Mapped[UUID] = mapped_column(ForeignKey("rooms.id"), primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    event_type: Mapped[str]
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    data: Mapped[dict] = mapped_column(JSONB)


class Receipt(Base):
    __tablename__ = "command_receipts"
    __table_args__ = (CheckConstraint("scope IN ('account', 'room')", name="scope"),)

    scope: Mapped[str] = mapped_column(primary_key=True)
    scope_id: Mapped[UUID] = mapped_column(primary_key=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    command_id: Mapped[UUID] = mapped_column(primary_key=True)
    payload_hash: Mapped[str]
    result: Mapped[dict] = mapped_column(JSONB)
