import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import choice, randbits
from uuid import UUID, uuid4

from sqlalchemy import func, select, text, union_all
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .auction import Bidder, Player, bid_error, next_price
from .bot_intents import (
    DEADLINE_BUFFER_MS,
    Intent,
    after_bid,
    bid_amount,
    next_intent,
    plan_lot,
)
from .bots import (
    BOT_NAMES,
    NATURAL_PROFILES,
    REACTION_GUARD_SECONDS,
    choose_bot,
    reaction_seconds,
)
from .catalog import Catalog, get_catalog
from .database import Account, Edition, Lot, Receipt, Room, RoomEvent, Seat
from .errors import ArenaError
from .rounds import choices, opening, shortlist
from .strength import evaluate

CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_ADVISORY_LOCK = 817309017


def timestamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


async def db_time(db: AsyncSession) -> datetime:
    return await db.scalar(select(func.clock_timestamp()))


def event_payload(event: RoomEvent) -> dict:
    return {
        "type": "room.event",
        "roomId": str(event.room_id),
        "seq": str(event.seq),
        "eventType": event.event_type,
        "payloadVersion": 1,
        "occurredAt": timestamp(event.occurred_at),
        "data": event.data,
    }


class Rooms:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self.sessions = sessions

    async def editions(self) -> list[dict]:
        async with self.sessions() as db:
            editions = (await db.scalars(select(Edition).order_by(Edition.id))).all()
            return [
                {
                    "id": edition.id,
                    "label": edition.label,
                    "synthetic": not edition.dataset_id.startswith("season-"),
                    **(
                        (await get_catalog(db, edition)).options()
                        if edition.dataset_id.startswith("season-")
                        else {}
                    ),
                    "mode": edition.mode,
                    "minRoster": edition.min_roster,
                    "maxRoster": edition.max_roster,
                    "rulesetId": edition.ruleset_id,
                    "datasetId": edition.dataset_id,
                }
                for edition in editions
            ]

    async def pool(self, edition_id: str) -> list[dict]:
        async with self.sessions() as db:
            edition = await db.get(Edition, edition_id)
            if not edition or not edition.dataset_id.startswith("season-"):
                raise ArenaError("EDITION_NOT_FOUND", "Season unavailable.", 404)
            catalog = await get_catalog(db, edition)
            return [
                {
                    **player.info,
                    "position": index,
                    "name": player.name,
                    "role": player.role,
                    "reserveMinor": str(player.reserve),
                }
                for index, player in enumerate(catalog.players, 1)
            ]

    async def discover(self) -> list[dict]:
        query = (
            select(Room.id, Edition.label, Edition.capacity, func.count(Seat.seat_no))
            .join(Edition, Edition.id == Room.edition_id)
            .join(Seat, Seat.room_id == Room.id)
            .where(
                Room.state == "LOBBY",
                Edition.mode == "multiplayer",
                Room.join_code.is_(None),
            )
            .group_by(Room.id, Edition.id)
            .order_by(Room.id)
            .limit(20)
        )
        async with self.sessions() as db:
            return [
                {
                    "roomId": str(room_id),
                    "edition": label,
                    "freeSeats": capacity - seats,
                }
                for room_id, label, capacity, seats in (await db.execute(query)).all()
            ]

    async def owned_solo_rooms(self, actor: UUID) -> list[dict]:
        async with self.sessions() as db:
            rooms = (
                await db.execute(
                    select(Room, Edition.label, Seat.team_code)
                    .join(Edition, Edition.id == Room.edition_id)
                    .join(Seat, (Seat.room_id == Room.id) & (Seat.account_id == actor))
                    .where(
                        Room.host_id == actor,
                        Edition.mode == "solo",
                        Room.join_code.is_(None),
                        Room.is_public.is_(False),
                    )
                    .order_by(
                        (Room.state == "ACTIVE").desc(),
                        (Room.state == "LOBBY").desc(),
                        Room.id,
                    )
                    .limit(20)
                )
            ).all()
            return [
                {
                    "roomId": str(room.id),
                    "edition": label,
                    "status": room.state,
                    "teamCode": code,
                }
                for room, label, code in rooms
            ]

    async def multiplayer_rooms(self, actor: UUID, public: bool = False) -> list[dict]:
        query = (
            select(Room.id, Edition.label, Room.state, Seat.team_code)
            .join(Edition, Edition.id == Room.edition_id)
            .join(Seat, Seat.room_id == Room.id)
            .where(
                Seat.account_id == actor,
                Room.is_public.is_(True) if public else Room.join_code.is_not(None),
            )
            .order_by(
                (Room.state == "ACTIVE").desc(), (Room.state == "LOBBY").desc(), Room.id
            )
            .limit(20)
        )
        async with self.sessions() as db:
            return [
                {
                    "roomId": str(room_id),
                    "edition": label,
                    "status": status,
                    "teamCode": team,
                }
                for room_id, label, status, team in (await db.execute(query)).all()
            ]

    async def public_lobbies(self) -> list[dict]:
        open_seats = func.count(Seat.bot_profile)
        query = (
            select(Room.id, Edition.label, open_seats)
            .join(Edition, Edition.id == Room.edition_id)
            .join(Seat, Seat.room_id == Room.id)
            .where(Room.state == "LOBBY", Room.is_public.is_(True))
            .group_by(Room.id, Edition.label)
            .having(open_seats > 0)
            .order_by(Room.id)
            .limit(20)
        )
        async with self.sessions() as db:
            return [
                {"roomId": str(room_id), "edition": label, "freeSeats": free}
                for room_id, label, free in (await db.execute(query)).all()
            ]

    @staticmethod
    async def _public_room(db, room_id, lock=False):
        query = select(Room).where(Room.id == room_id, Room.is_public.is_(True))
        room = await db.scalar(query.with_for_update() if lock else query)
        if room is None:
            raise ArenaError("ROOM_NOT_FOUND", "Public auction is unavailable.", 404)
        return room

    async def public_lookup(self, actor: UUID, room_id: UUID) -> dict:
        async with self.sessions() as db:
            room = await self._public_room(db, room_id)
            return await self._open_franchises(db, room, actor)

    async def public_join(
        self, actor: UUID, command: UUID, room_id: UUID, team_code: str
    ):
        async with self.sessions.begin() as db:
            room = await self._public_room(db, room_id, lock=True)
            return await self._claim_franchise(
                db, room, actor, command, team_code, "public_join"
            )

    @staticmethod
    async def _private_room(db, code, lock=False):
        query = select(Room).where(Room.join_code == code)
        room = await db.scalar(query.with_for_update() if lock else query)
        if room is None:
            raise ArenaError("ROOM_NOT_FOUND", "Room code is unavailable.", 404)
        return room

    async def private_lookup(self, actor: UUID, code: str) -> dict:
        async with self.sessions() as db:
            room = await self._private_room(db, code)
            return await self._open_franchises(db, room, actor)

    async def _open_franchises(self, db, room, actor):
        if await self._seat(db, room.id, actor):
            return {"roomId": str(room.id)}
        if room.state != "LOBBY":
            raise ArenaError("LOBBY_CLOSED", "This auction has already started.")
        catalog = await get_catalog(db, await db.get(Edition, room.edition_id))
        available = {seat.team_code for seat in await self._bot_seats(db, room.id)}
        return {
            "edition": catalog.edition.label,
            "teams": [
                team for team in catalog.options()["teams"] if team["code"] in available
            ],
        }

    async def private_join(self, actor: UUID, command: UUID, code: str, team_code: str):
        async with self.sessions.begin() as db:
            room = await self._private_room(db, code, lock=True)
            return await self._claim_franchise(
                db, room, actor, command, team_code, "private_join"
            )

    async def _claim_franchise(self, db, room, actor, command, team_code, action):
        key = ("room", room.id, actor, command)
        fingerprint = self._fingerprint(action, team_code)
        if (prior := await self._repeat(db, key, fingerprint)) is not None:
            return prior, None
        seat = await self._seat(db, room.id, actor)
        event = None
        if seat is None:
            if room.state != "LOBBY":
                raise ArenaError("LOBBY_CLOSED", "This auction has already started.")
            seat = await db.scalar(
                select(Seat).where(Seat.room_id == room.id, Seat.team_code == team_code)
            )
            if seat is None or seat.bot_profile is None:
                raise ArenaError(
                    "TEAM_TAKEN",
                    "That franchise is unavailable. Choose another.",
                    409,
                )
            seat.account_id = actor
            seat.bot_profile = None
            name = await db.scalar(
                select(Account.display_name).where(Account.id == actor)
            )
            catalog = await get_catalog(db, await db.get(Edition, room.edition_id))
            event = self._record(
                db,
                room,
                "member.joined",
                self._seat_view(seat, name, catalog, []),
                await db_time(db),
            )
        elif seat.team_code != team_code:
            raise ArenaError(
                "ALREADY_SEATED",
                "You already manage a franchise in this room.",
                409,
            )
        data = {"roomId": str(room.id), "seat": seat.seat_no}
        self._save(db, key, fingerprint, data)
        return data, event

    @staticmethod
    async def _new_code(db):
        await db.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": CODE_ADVISORY_LOCK}
        )
        while True:
            code = "".join(choice(CODE_ALPHABET) for _ in range(8))
            if await db.scalar(select(Room.id).where(Room.join_code == code)) is None:
                return code

    async def membership(self, room_id: UUID, actor: UUID) -> bool:
        async with self.sessions() as db:
            return bool(await self._seat(db, room_id, actor))

    async def create(
        self,
        actor: UUID,
        command: UUID,
        edition_id: str,
        team_code: str | None = None,
        private: bool = False,
        public: bool = False,
    ) -> tuple[dict, dict | None]:
        async with self.sessions.begin() as db:
            host_name = await db.scalar(
                select(Account.display_name)
                .where(Account.id == actor)
                .with_for_update()
            )
            key = ("account", actor, actor, command)
            fingerprint = (
                self._fingerprint("create-private", edition_id, team_code or "")
                if private
                else self._fingerprint("create-public", edition_id, team_code or "")
                if public
                else self._fingerprint(
                    "create", edition_id, *([team_code] if team_code else [])
                )
            )
            if public and private:
                raise ArenaError("INVALID_ACCESS", "Choose one room access mode.", 422)
            if (prior := await self._repeat(db, key, fingerprint)) is not None:
                return prior, None
            edition = await db.get(Edition, edition_id)
            if edition is None:
                raise ArenaError(
                    "EDITION_NOT_FOUND", "That edition is unavailable.", 404
                )
            catalog = await get_catalog(db, edition)
            if (private or public) and (edition.mode != "solo" or not catalog.teams):
                raise ArenaError(
                    "MULTIPLAYER_UNAVAILABLE",
                    "This edition has no franchise rooms.",
                    422,
                )
            if (catalog.teams and team_code not in catalog.teams) or (
                team_code and not catalog.teams
            ):
                raise ArenaError("INVALID_TEAM", "Choose an available franchise.", 422)
            order = [team_code] + [code for code in catalog.teams if code != team_code]

            def team_for(number):
                return order[number - 1] if catalog.teams else None

            def budget_for(number):
                return (
                    catalog.teams[team_for(number)]["purse"]
                    if catalog.teams
                    else edition.budget
                )

            owned_lobbies = await db.scalar(
                select(func.count())
                .select_from(Room)
                .where(Room.host_id == actor, Room.state == "LOBBY")
            )
            if owned_lobbies >= 3:
                raise ArenaError(
                    "PREVIEW_CAPACITY", "Use one of your existing lobbies.", 503
                )
            room = Room(
                id=uuid4(),
                edition_id=edition_id,
                host_id=actor,
                state="LOBBY",
                last_seq=0,
                bot_seed=randbits(63) if edition.mode == "solo" else None,
                schedule=opening(catalog),
                join_code=await self._new_code(db) if private else None,
                is_public=public,
            )
            db.add(room)
            await db.flush()
            db.add(
                Seat(
                    room_id=room.id,
                    seat_no=1,
                    account_id=actor,
                    remaining_budget=budget_for(1),
                    team_code=team_code,
                )
            )
            if edition.mode == "solo":
                db.add_all(
                    [
                        Seat(
                            room_id=room.id,
                            seat_no=number,
                            remaining_budget=budget_for(number),
                            team_code=team_for(number),
                            bot_profile=NATURAL_PROFILES[
                                (number - 2) % len(NATURAL_PROFILES)
                            ],
                        )
                        for number in range(2, edition.capacity + 1)
                    ]
                )
            data = {"roomId": str(room.id), "seat": 1}
            event = self._record(
                db,
                room,
                "member.joined",
                {
                    "seat": 1,
                    "name": team_code or host_name,
                    "remainingMinor": str(budget_for(1)),
                },
                await db_time(db),
            )
            self._save(db, key, fingerprint, data)
        return data, event

    async def lobby_command(
        self, room_id: UUID, actor: UUID, command: UUID, action: str
    ) -> tuple[dict, dict | None]:
        async with self.sessions.begin() as db:
            room = await self._lock(db, room_id)
            seat = await self._seat(db, room_id, actor)
            if room.bot_seed is not None and seat is None:
                raise ArenaError("ROOM_NOT_FOUND", "Room unavailable.", 404)
            if action == "start" and (seat is None or actor != room.host_id):
                raise ArenaError(
                    "FORBIDDEN" if seat else "ROOM_NOT_FOUND",
                    "Only the host can open the lot." if seat else "Room unavailable.",
                    403 if seat else 404,
                )
            key = ("room", room_id, actor, command)
            fingerprint = self._fingerprint(action)
            if (prior := await self._repeat(db, key, fingerprint)) is not None:
                return prior, None
            if room.state != "LOBBY":
                raise ArenaError("LOBBY_CLOSED", "The lobby is closed.")
            edition = await db.get(Edition, room.edition_id)
            event = None
            if action == "join":
                if seat is None:
                    seats = (
                        await db.scalars(
                            select(Seat.seat_no).where(Seat.room_id == room_id)
                        )
                    ).all()
                    seat_no = len(seats) + 1
                    if seat_no > edition.capacity:
                        raise ArenaError("ROOM_FULL", "The room is full.")
                    seat = Seat(
                        room_id=room_id,
                        seat_no=seat_no,
                        account_id=actor,
                        remaining_budget=edition.budget,
                    )
                    db.add(seat)
                    name = await db.scalar(
                        select(Account.display_name).where(Account.id == actor)
                    )
                    event = self._record(
                        db,
                        room,
                        "member.joined",
                        {
                            "seat": seat_no,
                            "name": name,
                            "remainingMinor": str(edition.budget),
                        },
                        await db_time(db),
                    )
                data = {"roomId": str(room_id), "seat": seat.seat_no}
            else:
                await self._admit(db)
                now = await db_time(db)
                catalog = await get_catalog(db, edition)
                lot, event = await self._open(db, room, catalog, 1, now)
                data = {"roomId": str(room_id), "lotId": str(lot.id)}
            self._save(db, key, fingerprint, data)
        return data, event

    @staticmethod
    async def _admit(db):
        # Paused nominations use no timer slot. Recheck atomically before resuming.
        await db.execute(text("SELECT pg_advisory_xact_lock(817309015)"))
        active = await db.scalar(
            select(func.count())
            .select_from(Room)
            .where(Room.state == "ACTIVE", Room.schedule["pending"].astext.is_(None))
        )
        if active >= 3:
            raise ArenaError("PREVIEW_CAPACITY", "Three rooms are already live.", 503)

    async def nominate(self, room_id, actor, command, stage, positions):
        async with self.sessions.begin() as db:
            room = await self._lock(db, room_id)
            seat = await self._seat(db, room_id, actor)
            is_host = room.host_id == actor
            if seat is None or (
                not is_host and room.join_code is None and not room.is_public
            ):
                raise ArenaError("ROOM_NOT_FOUND", "Room unavailable.", 404)
            key = ("room", room_id, actor, command)
            selected = set(positions)
            fingerprint = self._fingerprint(
                "nominate", stage, *map(str, sorted(selected))
            )
            if (prior := await self._repeat(db, key, fingerprint)) is not None:
                return prior, None
            schedule = room.schedule
            if room.state != "ACTIVE" or not schedule or schedule["pending"] != stage:
                raise ArenaError("ROUND_CLOSED", "This nomination round has closed.")
            catalog = await get_catalog(db, await db.get(Edition, room.edition_id))
            sold = await self._sold(db, room.id)
            candidates = choices(catalog, stage, {self._index(lot) for lot in sold})
            if not selected <= {item["position"] for item in candidates}:
                raise ArenaError(
                    "INVALID_NOMINATION", "Choose available players only.", 422
                )
            saved = schedule.get("humanPicks", {})
            if not is_host:
                room.schedule = {
                    **schedule,
                    "humanPicks": {**saved, str(seat.seat_no): sorted(selected)},
                }
                result = {"roomId": str(room_id), "saved": True}
                self._save(db, key, fingerprint, result)
                return result, self._record(
                    db,
                    room,
                    "round.nominated",
                    {"seat": seat.seat_no},
                    await db_time(db),
                )
            selected.update(
                position for nominations in saved.values() for position in nominations
            )
            bots = [
                self._bidder_view(seat, sold, catalog)
                for seat in await self._bot_seats(db, room.id)
            ]
            order, supporters = shortlist(
                catalog, candidates, selected, bots, room.bot_seed, stage
            )
            now = await db_time(db)
            if order:
                await self._admit(db)
            room.schedule = {
                **schedule,
                "stage": stage,
                "pending": None,
                "order": schedule["order"] + order,
                "supporters": supporters,
                "humanPicks": {},
            }
            if order:
                _, event = await self._open(
                    db, room, catalog, len(schedule["order"]) + 1, now
                )
            else:
                room.schedule = {
                    **room.schedule,
                    "pending": "recall" if stage == "accelerated" else None,
                }
                if stage == "recall":
                    await self._finish(db, room, catalog, sold)
                event = self._record(
                    db,
                    room,
                    "round.changed",
                    self._round_view(room, catalog, sold),
                    now,
                )
            result = {"roomId": str(room_id), "nominated": len(order)}
            self._save(db, key, fingerprint, result)
        return result, event

    async def bid(
        self, room_id: UUID, actor: UUID, command: UUID, lot_id: UUID, value: int
    ) -> tuple[dict, dict | None]:
        async with self.sessions.begin() as db:
            room = await self._lock(db, room_id)
            seat = await self._seat(db, room_id, actor)
            if seat is None:
                raise ArenaError("ROOM_NOT_FOUND", "Room unavailable.", 404)

            key = ("room", room_id, actor, command)
            fingerprint = self._fingerprint("bid", str(lot_id), str(value))
            if (prior := await self._repeat(db, key, fingerprint)) is not None:
                return prior, None

            lot = await self._current_lot(db, room_id)
            now = await db_time(db)
            data = {"type": "command.result", "commandId": str(command)}
            event = None
            if lot is None or lot.id != lot_id:
                problem = "LOT_MISMATCH"
            elif (
                room.state != "ACTIVE"
                or lot.closed_at is not None
                or now >= lot.deadline
            ):
                problem = "BID_CLOSED"
            else:
                catalog = await get_catalog(db, await db.get(Edition, room.edition_id))
                bidder = await self._bidder(db, seat, catalog)
                problem = bid_error(
                    catalog.rules,
                    catalog.players[Rooms._index(lot) - 1],
                    bidder,
                    lot.leader_seat_no,
                    lot.leader_amount,
                    value,
                )
                if problem is None:
                    event = self._accept(
                        db, room, lot, catalog, seat.seat_no, value, now
                    )
            if problem:
                data.update(status="rejected", code=problem, retryable=False)
            else:
                data.update(status="accepted", eventSeq=event["seq"])
            self._save(db, key, fingerprint, data)
        return data, event

    @staticmethod
    def _schedule():
        lot_deadlines = select(
            Lot.room_id.label("room_id"),
            func.least(Lot.deadline, Lot.bot_due_at).label("due"),
        ).where(Lot.closed_at.is_(None))
        upcoming = select(
            Room.id.label("room_id"), Room.next_lot_at.label("due")
        ).where(Room.next_lot_at.is_not(None))
        return union_all(lot_deadlines, upcoming).subquery()

    async def due_rooms(self) -> list[UUID]:
        schedule = self._schedule()
        async with self.sessions() as db:
            query = (
                select(schedule.c.room_id)
                .where(schedule.c.due <= func.clock_timestamp())
                .order_by(schedule.c.due)
                .limit(3)
            )
            return list((await db.scalars(query)).all())

    async def next_deadline_delay(self) -> float | None:
        schedule = self._schedule()
        async with self.sessions() as db:
            deadline, now = (
                await db.execute(
                    select(func.min(schedule.c.due), func.clock_timestamp())
                )
            ).one()
        return None if deadline is None else max((deadline - now).total_seconds(), 0.0)

    async def advance(self, room_id: UUID) -> dict | None:
        async with self.sessions.begin() as db:
            room = await self._lock(db, room_id)
            if room.state != "ACTIVE":
                return None
            now = await db_time(db)
            lot = await self._current_lot(db, room_id)
            if lot is None:
                return None
            if room.next_lot_at is not None and now >= room.next_lot_at:
                catalog = await get_catalog(db, await db.get(Edition, room.edition_id))
                _, event = await self._open(db, room, catalog, lot.position + 1, now)
                return event
            if lot.closed_at is not None:
                return None
            if now >= lot.deadline:
                catalog = await get_catalog(db, await db.get(Edition, room.edition_id))
                return await self._settle(db, room, lot, catalog, now)
            if lot.bot_due_at is None or now < lot.bot_due_at:
                return None
            if (lot.deadline - now).total_seconds() <= REACTION_GUARD_SECONDS:
                lot.bot_due_at = None
                return None
            catalog = await get_catalog(db, await db.get(Edition, room.edition_id))
            if lot.bot_intents is not None:
                return await self._planned_bot_bid(db, room, lot, catalog, now)
            return await self._legacy_bot_bid(db, room, lot, catalog, now)

    async def _open(
        self, db, room: Room, catalog: Catalog, position: int, now: datetime
    ) -> tuple[Lot, dict]:
        index = room.schedule["order"][position - 1] if room.schedule else position
        duration = catalog.edition.duration_seconds
        if room.schedule and room.schedule["stage"] != "opening":
            duration = catalog.rules.accelerated_seconds
        lot = Lot(
            id=uuid4(),
            room_id=room.id,
            position=position,
            player_position=index,
            deadline=now + timedelta(seconds=duration),
        )
        db.add(lot)
        room.next_lot_at = None
        room.state = "ACTIVE"
        event = self._record(
            db,
            room,
            "room.started" if position == 1 else "lot.opened",
            {
                "lot": self._lot_view(lot, catalog),
                **self._round_view(room, catalog, []),
            },
            now,
        )
        if room.bot_seed is not None:
            seats = await self._bot_seats(db, room.id)
            if seats and seats[0].bot_profile in NATURAL_PROFILES:
                sold = await self._sold(db, room.id)
                bidders = [self._bidder_view(seat, sold, catalog) for seat in seats]
                self._store_intents(
                    lot,
                    plan_lot(
                        catalog.rules,
                        catalog.players[index - 1],
                        bidders,
                        len(catalog.players) - position + 1,
                        room.bot_seed,
                        position,
                        self._millis(now),
                        self._millis(lot.deadline),
                        tuple(
                            (room.schedule or {})
                            .get("supporters", {})
                            .get(str(index), [])
                        ),
                    ),
                )
            else:
                self._schedule_legacy_bot(room, lot, now)
        return lot, event

    def _accept(
        self,
        db,
        room: Room,
        lot: Lot,
        catalog: Catalog,
        seat: int,
        amount: int,
        now: datetime,
    ) -> dict:
        displaced = lot.leader_seat_no
        if catalog.rules.extension_seconds:
            lot.deadline = max(
                lot.deadline, now + timedelta(seconds=catalog.rules.extension_seconds)
            )
        lot.leader_amount = amount
        lot.leader_seat_no = seat
        event = self._record(
            db,
            room,
            "bid.accepted",
            {
                "lotId": str(lot.id),
                "leaderSeat": seat,
                "amountMinor": str(amount),
                "deadlineAt": timestamp(lot.deadline),
                "nextBidMinor": str(
                    next_price(
                        catalog.players[Rooms._index(lot) - 1], amount, catalog.rules
                    )
                ),
            },
            now,
        )
        if lot.bot_intents is None:
            self._schedule_legacy_bot(room, lot, now)
        else:
            self._store_intents(
                lot,
                after_bid(
                    self._read_intents(lot),
                    seat,
                    displaced,
                    next_price(
                        catalog.players[self._index(lot) - 1], amount, catalog.rules
                    ),
                    self._millis(now),
                    self._millis(lot.deadline),
                    room.bot_seed,
                    room.last_seq,
                    variable_tempo=bool(catalog.teams),
                ),
            )
        return event

    @staticmethod
    def _schedule_legacy_bot(room: Room, lot: Lot, now: datetime) -> None:
        if room.bot_seed is None:
            return
        due = now + timedelta(seconds=reaction_seconds(room.bot_seed, room.last_seq))
        guard = lot.deadline - timedelta(seconds=REACTION_GUARD_SECONDS)
        lot.bot_due_at = due if due < guard else None

    @staticmethod
    async def _bot_seats(db: AsyncSession, room_id: UUID) -> list[Seat]:
        return list(
            (
                await db.scalars(
                    select(Seat)
                    .where(
                        Seat.room_id == room_id,
                        Seat.bot_profile.is_not(None),
                    )
                    .order_by(Seat.seat_no)
                )
            ).all()
        )

    @staticmethod
    def _millis(moment: datetime) -> int:
        return int(moment.timestamp() * 1000)

    @staticmethod
    def _read_intents(lot: Lot) -> list[Intent]:
        return [Intent(**intent) for intent in lot.bot_intents or []]

    @staticmethod
    def _store_intents(lot: Lot, plans: list[Intent]) -> None:
        lot.bot_intents = [asdict(intent) for intent in plans]
        pending = next_intent(plans)
        lot.bot_due_at = (
            datetime.fromtimestamp(pending.due_ms / 1000, tz=UTC) if pending else None
        )

    async def _planned_bot_bid(
        self, db: AsyncSession, room: Room, lot: Lot, catalog: Catalog, now: datetime
    ) -> dict | None:
        plans = self._read_intents(lot)
        planned = next_intent(plans)
        now_ms = self._millis(now)
        if planned is None or now_ms >= self._millis(lot.deadline) - DEADLINE_BUFFER_MS:
            self._store_intents(lot, [])
            return None
        if planned.due_ms > now_ms:
            self._store_intents(lot, plans)
            return None
        seat = await db.get(Seat, (room.id, planned.seat))
        player = catalog.players[Rooms._index(lot) - 1]
        amount = bid_amount(
            catalog.rules,
            player,
            lot.leader_amount,
            planned,
            room.bot_seed,
            room.last_seq,
        )
        if (
            seat is not None
            and seat.bot_profile in NATURAL_PROFILES
            and amount <= planned.ceiling
        ):
            bidder = await self._bidder(db, seat, catalog)
            if (
                bid_error(
                    catalog.rules,
                    player,
                    bidder,
                    lot.leader_seat_no,
                    lot.leader_amount,
                    amount,
                )
                is None
            ):
                return self._accept(db, room, lot, catalog, seat.seat_no, amount, now)
        self._store_intents(
            lot, [intent for intent in plans if intent.seat != planned.seat]
        )
        return None

    async def _legacy_bot_bid(
        self, db, room: Room, lot: Lot, catalog: Catalog, now: datetime
    ) -> dict | None:
        seats = await self._bot_seats(db, room.id)
        sold = await self._sold(db, room.id)
        bidders = [self._bidder_view(seat, sold, catalog) for seat in seats]
        player = catalog.players[Rooms._index(lot) - 1]
        candidate = choose_bot(
            catalog.rules,
            player,
            bidders,
            lot.leader_seat_no,
            lot.leader_amount,
            len(catalog.players) - lot.position + 1,
            room.bot_seed,
            room.last_seq,
        )
        if candidate is None:
            lot.bot_due_at = None
            return None
        amount = next_price(player, lot.leader_amount, catalog.rules)
        return self._accept(db, room, lot, catalog, candidate.seat, amount, now)

    async def _settle(
        self, db, room: Room, lot: Lot, catalog: Catalog, now: datetime
    ) -> dict:
        lot.closed_at = now
        lot.bot_due_at = None
        lot.bot_intents = None
        sold = await self._sold(db, room.id) if room.schedule else []
        complete = lot.position == len(catalog.players)
        if room.schedule:
            all_full = sum(len(team["squad"]) for team in catalog.teams.values()) + len(
                sold
            ) >= (catalog.rules.max_roster * len(catalog.teams))
            complete = all_full
            if not complete and lot.position == len(room.schedule["order"]):
                pending = {
                    "opening": "accelerated",
                    "accelerated": "recall",
                    "recall": None,
                }[room.schedule["stage"]]
                room.schedule = {**room.schedule, "pending": pending}
                complete = pending is None
        if complete:
            await self._finish(db, room, catalog, sold)
        elif not room.schedule or not room.schedule["pending"]:
            room.next_lot_at = now + timedelta(seconds=2)
        data = {
            "lotId": str(lot.id),
            "disposition": "UNSOLD",
            "roomComplete": complete,
            **self._round_view(room, catalog, sold),
            "nextLotAt": timestamp(room.next_lot_at) if room.next_lot_at else None,
        }
        if lot.leader_seat_no is not None:
            seat = await db.get(Seat, (room.id, lot.leader_seat_no))
            seat.remaining_budget -= lot.leader_amount
            data.update(
                disposition="SOLD",
                winnerSeat=seat.seat_no,
                amountMinor=str(lot.leader_amount),
                remainingMinor=str(seat.remaining_budget),
                acquisition=self._acquisition(lot, catalog),
            )
        return self._record(db, room, "lot.closed", data, now)

    async def _finish(self, db, room, catalog, sold):
        room.state = "COMPLETE"
        if not catalog.scoring:
            return
        seats = (
            await db.scalars(
                select(Seat).where(Seat.room_id == room.id).order_by(Seat.seat_no)
            )
        ).all()
        standings = []
        for seat in seats:
            squad = catalog.retained(seat.team_code) + [
                self._acquisition(lot, catalog)
                for lot in sold
                if lot.leader_seat_no == seat.seat_no
            ]
            standings.append(
                {
                    "seat": seat.seat_no,
                    "code": seat.team_code,
                    "franchise": catalog.teams[seat.team_code]["name"],
                    **evaluate(
                        squad,
                        catalog.as_of,
                        catalog.scoring["xiOverseas"],
                        catalog.rules.min_roster,
                        catalog.rules.max_roster,
                        catalog.rules.overseas_limit,
                    ),
                }
            )
        standings.sort(
            key=lambda team: (not team["eligible"], -team["strength"], team["code"])
        )
        best = next((team["strength"] for team in standings if team["eligible"]), None)
        results = {
            "method": catalog.scoring["method"],
            "teams": standings,
            "winners": [
                team["seat"]
                for team in standings
                if team["eligible"] and team["strength"] == best
            ],
        }
        room.schedule = {**room.schedule, "results": results}

    @staticmethod
    def _index(lot: Lot) -> int:
        return lot.player_position or lot.position

    @staticmethod
    def _round_view(room, catalog, sold):
        if not room.schedule:
            return {}
        pending = room.schedule["pending"]
        return {
            "stage": room.schedule["stage"],
            "pendingRound": pending,
            "lotCount": len(room.schedule["order"]),
            "status": room.state,
            "nominatedSeats": [
                int(seat) for seat in room.schedule.get("humanPicks", {})
            ],
            **(
                {"results": room.schedule["results"]}
                if "results" in room.schedule
                else {}
            ),
            "candidates": choices(catalog, pending, {Rooms._index(lot) for lot in sold})
            if pending
            else [],
        }

    @staticmethod
    async def _current_lot(db: AsyncSession, room_id: UUID) -> Lot | None:
        return await db.scalar(
            select(Lot)
            .where(Lot.room_id == room_id)
            .order_by(Lot.position.desc())
            .limit(1)
        )

    @staticmethod
    async def _sold(db: AsyncSession, room_id: UUID) -> list[Lot]:
        return list(
            (
                await db.scalars(
                    select(Lot)
                    .where(
                        Lot.room_id == room_id,
                        Lot.closed_at.is_not(None),
                        Lot.leader_seat_no.is_not(None),
                    )
                    .order_by(Lot.position)
                )
            ).all()
        )

    async def _bidder(self, db: AsyncSession, seat: Seat, catalog: Catalog) -> Bidder:
        return self._bidder_view(seat, await self._sold(db, seat.room_id), catalog)

    @staticmethod
    def _bidder_view(seat: Seat, sold: list[Lot], catalog: Catalog) -> Bidder:
        retained = tuple(
            Player(row["name"], row["role"], 0, 0, row["overseas"], row)
            for row in catalog.retained(seat.team_code)
        )
        squad = retained + tuple(
            catalog.players[Rooms._index(lot) - 1]
            for lot in sold
            if lot.leader_seat_no == seat.seat_no
        )
        return Bidder(seat.seat_no, seat.remaining_budget, squad, seat.bot_profile)

    @staticmethod
    def _acquisition(lot: Lot, catalog: Catalog) -> dict:
        player = catalog.players[Rooms._index(lot) - 1]
        fee = {}
        if player.overseas and catalog.rules.overseas_fee_cap is not None:
            player_fee = min(lot.leader_amount, catalog.rules.overseas_fee_cap)
            fee = {
                "feeMinor": str(player_fee),
                "feeExcessMinor": str(lot.leader_amount - player_fee),
            }
        return {
            "position": lot.position,
            "name": player.name,
            "role": player.role,
            "priceMinor": str(lot.leader_amount),
            **(player.info or {}),
            **fee,
        }

    async def sync(self, room_id: UUID, actor: UUID, cursor: int | None) -> list[dict]:
        async with self.sessions.begin() as db:
            await db.execute(
                text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            )
            room = await db.get(Room, room_id)
            own = await self._seat(db, room_id, actor)
            if room is None or own is None:
                raise ArenaError("ROOM_NOT_FOUND", "Room unavailable.", 404)
            high_water = room.last_seq
            if (
                cursor is not None
                and 0 <= cursor <= high_water
                and high_water - cursor <= 250
            ):
                events = (
                    await db.scalars(
                        select(RoomEvent)
                        .where(RoomEvent.room_id == room_id, RoomEvent.seq > cursor)
                        .order_by(RoomEvent.seq)
                    )
                ).all()
                if len(events) == high_water - cursor:
                    frames = [event_payload(item) for item in events]
                else:
                    frames = [await self._snapshot(db, room, own)]
            else:
                frames = [await self._snapshot(db, room, own)]
            frames.append(
                {
                    "type": "sync.complete",
                    "asOfSeq": str(high_water),
                    "serverTime": timestamp(await db_time(db)),
                }
            )
            return frames

    @staticmethod
    def _seat_view(seat, manager, catalog, sold):
        return {
            "seat": seat.seat_no,
            "name": seat.team_code or manager or BOT_NAMES[seat.seat_no - 2],
            "franchise": catalog.teams[seat.team_code]["name"]
            if seat.team_code
            else None,
            "manager": manager,
            "bot": seat.bot_profile is not None,
            "remainingMinor": str(seat.remaining_budget),
            "squad": catalog.retained(seat.team_code)
            + [
                Rooms._acquisition(item, catalog)
                for item in sold
                if item.leader_seat_no == seat.seat_no
            ],
        }

    async def _snapshot(self, db: AsyncSession, room: Room, own: Seat) -> dict:
        edition = await db.get(Edition, room.edition_id)
        catalog = await get_catalog(db, edition)
        lot = await self._current_lot(db, room.id)
        sold = await self._sold(db, room.id)
        seats = (
            await db.execute(
                select(Seat, Account.display_name)
                .outerjoin(Account, Account.id == Seat.account_id)
                .where(Seat.room_id == room.id)
                .order_by(Seat.seat_no)
            )
        ).all()
        return {
            "type": "room.snapshot",
            "asOfSeq": str(room.last_seq),
            "state": {
                "roomId": str(room.id),
                "status": room.state,
                "edition": edition.label,
                "variant": catalog.variant,
                "source": catalog.source,
                "mode": edition.mode,
                "privateRoom": room.join_code is not None,
                "publicRoom": room.is_public,
                "joinCode": room.join_code if room.state == "LOBBY" else None,
                "yourSeat": own.seat_no,
                "isHost": own.account_id == room.host_id,
                "lotCount": len(catalog.players),
                "unit": catalog.unit,
                "asOf": catalog.as_of,
                "overseasLimit": catalog.rules.overseas_limit,
                **self._round_view(room, catalog, sold),
                "minRoster": edition.min_roster,
                "maxRoster": edition.max_roster,
                "roleLimit": edition.role_limit,
                "minReserveMinor": str(edition.reserve),
                "nextLotAt": timestamp(room.next_lot_at) if room.next_lot_at else None,
                "seats": [
                    self._seat_view(seat, name, catalog, sold) for seat, name in seats
                ],
                "lot": self._lot_view(lot, catalog) if lot else None,
            },
        }

    @staticmethod
    def _lot_view(lot: Lot, catalog: Catalog) -> dict:
        player = catalog.players[Rooms._index(lot) - 1]
        return {
            "id": str(lot.id),
            "athlete": player.name,
            **(player.info or {}),
            "role": player.role,
            "rating": player.rating,
            "position": lot.position,
            "reserveMinor": str(player.reserve),
            "nextBidMinor": str(next_price(player, lot.leader_amount, catalog.rules)),
            "leaderSeat": lot.leader_seat_no,
            "leaderMinor": None
            if lot.leader_amount is None
            else str(lot.leader_amount),
            "deadlineAt": timestamp(lot.deadline),
            "closed": lot.closed_at is not None,
        }

    @staticmethod
    async def _seat(db: AsyncSession, room_id: UUID, actor: UUID) -> Seat | None:
        return await db.scalar(
            select(Seat).where(Seat.room_id == room_id, Seat.account_id == actor)
        )

    @staticmethod
    async def _lock(db: AsyncSession, room_id: UUID) -> Room:
        room = await db.scalar(select(Room).where(Room.id == room_id).with_for_update())
        if room is None:
            raise ArenaError("ROOM_NOT_FOUND", "Room unavailable.", 404)
        return room

    @staticmethod
    def _record(
        db: AsyncSession, room: Room, event_type: str, data: dict, now: datetime
    ) -> dict:
        room.last_seq += 1
        event = RoomEvent(
            room_id=room.id,
            seq=room.last_seq,
            event_type=event_type,
            occurred_at=now,
            data=data,
        )
        db.add(event)
        return event_payload(event)

    @staticmethod
    def _fingerprint(action: str, *args: str) -> str:
        return sha256(
            json.dumps([action, *args], separators=(",", ":")).encode()
        ).hexdigest()

    @staticmethod
    async def _repeat(db: AsyncSession, key: tuple, fingerprint: str) -> dict | None:
        receipt = await db.get(Receipt, key)
        if receipt is None:
            return None
        if receipt.payload_hash != fingerprint:
            raise ArenaError(
                "IDEMPOTENCY_CONFLICT", "This command ID was already used."
            )
        return receipt.result

    @staticmethod
    def _save(db: AsyncSession, key: tuple, fingerprint: str, data: dict) -> None:
        scope, scope_id, actor_id, command_id = key
        db.add(
            Receipt(
                scope=scope,
                scope_id=scope_id,
                actor_id=actor_id,
                command_id=command_id,
                payload_hash=fingerprint,
                result=data,
            )
        )
