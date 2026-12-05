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


class Room(Base):
    __tablename__ = "rooms"
    __table_args__ = (
        CheckConstraint("state IN ('LOBBY', 'ACTIVE', 'COMPLETE')", name="state"),
        CheckConstraint("last_seq >= 0", name="seq"),
        Index("ix_rooms_state_id", "state", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    edition_id: Mapped[str] = mapped_column(ForeignKey("editions.id"))
    host_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"))
    state: Mapped[str]
    last_seq: Mapped[int] = mapped_column(BigInteger, default=0)


class Seat(Base):
    __tablename__ = "room_seats"
    __table_args__ = (
        UniqueConstraint("room_id", "account_id"),
        CheckConstraint("remaining_budget >= 0", name="budget"),
        CheckConstraint("seat_no BETWEEN 1 AND 10", name="seat_no"),
    )

    room_id: Mapped[UUID] = mapped_column(ForeignKey("rooms.id"), primary_key=True)
    seat_no: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"))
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
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    room_id: Mapped[UUID] = mapped_column(ForeignKey("rooms.id"), unique=True)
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
