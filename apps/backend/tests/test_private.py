"""Private IPL rooms share one transactional auction across human and bot seats."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from arena.database import Edition
from arena.errors import ArenaError
from arena.identity import Identity
from arena.ipl2027 import POLICY
from arena.rooms import Rooms


def test_private_room_claims_bidding_reconnect_and_nominations(settings):
    async def scenario():
        engine = create_async_engine(settings.database_url)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            identity, rooms = Identity(sessions, settings), Rooms(sessions)
            actors = []
            for name in ("Host", "Guest One", "Guest Two"):
                token = await identity.login("local", name, name, None)
                actors.append((await identity.account(token)).id)
            host, *guests = actors
            teams = [
                {
                    "code": f"T{i}",
                    "name": f"Team {i}",
                    "purse": 1000 if i < 2 else 1,
                    "squad": [],
                }
                for i in range(10)
            ]
            players = [
                {
                    "name": name,
                    "role": "Batter",
                    "rating": 0,
                    "reserve": 30,
                    "info": {
                        "form": None,
                        "setCode": "S",
                        "country": "India",
                        "overseas": False,
                    },
                }
                for name in ("Opening Player", "Guest Nomination")
            ]
            async with sessions.begin() as db:
                db.add(
                    Edition(
                        id="private-fixture",
                        label="Private Test Season",
                        athlete="Opening Player",
                        role="Batter",
                        budget=1000,
                        reserve=30,
                        increment=5,
                        duration_seconds=16,
                        capacity=10,
                        mode="solo",
                        ruleset_id="test",
                        dataset_id="season-" + uuid4().hex,
                        min_roster=1,
                        max_roster=25,
                        role_limit=25,
                        season={
                            "teams": teams,
                            "players": players,
                            "unit": "INR_LAKH",
                            "asOf": "2026-12-06",
                            "rules": {**POLICY, "accelerated_after": 1},
                        },
                    )
                )

            command = uuid4()
            created, _ = await rooms.create(
                host, command, "private-fixture", "T0", private=True
            )
            assert await rooms.create(
                host, command, "private-fixture", "T0", private=True
            ) == (created, None)
            room_id = UUID(created["roomId"])

            async def state(actor):
                return (await rooms.sync(room_id, actor, None))[0]["state"]

            lobby = await state(host)
            code = lobby["joinCode"]
            assert len(code) == 8 and lobby["privateRoom"]
            assert sum(seat["bot"] for seat in lobby["seats"]) == 9
            assert await rooms.discover() == []
            assert await rooms.owned_solo_rooms(host) == []
            assert await rooms.private_rooms(guests[0]) == []
            with pytest.raises(ArenaError, match="Room unavailable"):
                await rooms.lobby_command(room_id, guests[0], uuid4(), "join")
            assert len((await rooms.private_lookup(guests[0], code))["teams"]) == 9

            join_ids = [uuid4(), uuid4()]
            claims = await asyncio.gather(
                *(
                    rooms.private_join(g, cmd, code, "T1")
                    for g, cmd in zip(guests, join_ids, strict=True)
                ),
                return_exceptions=True,
            )
            assert (
                sum(
                    isinstance(result, ArenaError) and result.code == "TEAM_TAKEN"
                    for result in claims
                )
                == 1
            )
            index = next(
                i
                for i, result in enumerate(claims)
                if not isinstance(result, Exception)
            )
            guest, outsider = guests[index], guests[1 - index]
            guest_result, event = claims[index]
            assert event["data"]["bot"] is False and event["data"]["seat"] == 2
            assert await rooms.private_join(guest, join_ids[index], code, "T1") == (
                guest_result,
                None,
            )
            assert len(await rooms.private_rooms(guest)) == 1
            with pytest.raises(ArenaError, match="Only the host"):
                await rooms.lobby_command(room_id, guest, uuid4(), "start")
            await rooms.lobby_command(room_id, host, uuid4(), "start")
            with pytest.raises(ArenaError, match="already started"):
                await rooms.private_join(outsider, uuid4(), code, "T2")
            assert await rooms.private_lookup(guest, code) == {"roomId": str(room_id)}
            view = await state(guest)
            assert view["joinCode"] is None and view["yourSeat"] == 2
            assert (
                len(view["seats"]) == 10
                and sum(seat["bot"] for seat in view["seats"]) == 8
            )

            lot = UUID(view["lot"]["id"])
            bids = await asyncio.gather(
                *(rooms.bid(room_id, a, uuid4(), lot, 30) for a in (host, guest))
            )
            assert sum(result["status"] == "accepted" for result, _ in bids) == 1
            assert (await state(host))["lot"] == (await state(guest))["lot"]

            async with sessions.begin() as db:
                await db.execute(
                    text(
                        "UPDATE auction_lots SET deadline=clock_timestamp()-interval '1 second' WHERE room_id=:id"
                    ),
                    {"id": room_id},
                )
            await rooms.advance(room_id)
            result, nominated = await rooms.nominate(
                room_id, guest, uuid4(), "accelerated", [2]
            )
            assert result["saved"] and nominated["eventType"] == "round.nominated"
            assert (await state(host))["nominatedSeats"] == [2]
            await rooms.nominate(room_id, host, uuid4(), "accelerated", [])
            assert (await state(guest))["lot"]["athlete"] == "Guest Nomination"
        finally:
            await engine.dispose()

    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(scenario())
