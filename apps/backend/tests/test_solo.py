import asyncio
from collections import Counter
from dataclasses import replace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from test_foundation import app_client, connect, read_until, sign_in, write

from arena.bot_intents import Intent, next_intent
from arena.database import Lot
from arena.errors import ArenaError
from arena.identity import Identity
from arena.rooms import Rooms


@pytest.mark.parametrize(
    ("edition", "lot_count", "budget", "maximum", "role_limit"),
    [("solo-classic-v1", 26, 1200, 3, 2), ("solo-sprint-v1", 14, 800, 2, 1)],
)
def test_full_solo_game_in_postgresql(
    settings, edition, lot_count, budget, maximum, role_limit
):
    async def scenario():
        engine = create_async_engine(settings.database_url)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            identity, rooms = Identity(sessions, settings), Rooms(sessions)
            token = await identity.login("local", "amber", "Amber", None)
            actor = (await identity.account(token)).id
            stranger_token = await identity.login("local", "indigo", "Indigo", None)
            stranger = (await identity.account(stranger_token)).id
            command = uuid4()
            created, _ = await rooms.create(actor, command, edition)
            repeated, event = await rooms.create(actor, command, edition)
            assert repeated == created and event is None
            room_id = UUID(created["roomId"])
            assert await rooms.discover() == []
            assert not await rooms.membership(room_id, stranger)
            with pytest.raises(ArenaError, match="Room unavailable"):
                await rooms.lobby_command(room_id, stranger, uuid4(), "join")
            assert await rooms.owned_solo_rooms(stranger) == []
            first = (await rooms.sync(room_id, actor, None))[0]["state"]
            assert len(first["seats"]) == 10
            assert sum(seat["bot"] for seat in first["seats"]) == 9
            start, _ = await rooms.lobby_command(room_id, actor, uuid4(), "start")
            assert first["lotCount"] == lot_count
            human_wins = 0
            for position in range(1, lot_count + 1):
                snapshot = (await rooms.sync(room_id, actor, None))[0]["state"]
                lot = snapshot["lot"]
                assert lot["position"] == position

                if position <= 2:
                    amount = int(lot["nextBidMinor"])
                    bid, _ = await rooms.bid(
                        room_id, actor, uuid4(), UUID(lot["id"]), amount
                    )
                    if bid["status"] == "accepted":
                        human_wins += 1
                else:
                    async with sessions.begin() as db:
                        current = await db.scalar(
                            select(Lot).where(
                                Lot.room_id == room_id,
                                Lot.closed_at.is_(None),
                            )
                        )
                        intents = [Intent(**item) for item in current.bot_intents]
                        pending = next_intent(intents)
                        if pending:
                            rooms._store_intents(
                                current,
                                [
                                    replace(intent, due_ms=0)
                                    if intent.seat == pending.seat
                                    else intent
                                    for intent in intents
                                ],
                            )
                    ticks = await asyncio.gather(
                        rooms.advance(room_id), rooms.advance(room_id)
                    )
                    committed = [event for event in ticks if event]
                    assert len(committed) <= 1
                    assert all(
                        event["eventType"] == "bid.accepted" for event in committed
                    )

                async with sessions.begin() as db:
                    await db.execute(
                        text(
                            "UPDATE auction_lots SET deadline = clock_timestamp() - interval '1 millisecond' "
                            "WHERE room_id = :room_id AND closed_at IS NULL"
                        ),
                        {"room_id": room_id},
                    )
                settlements = await asyncio.gather(
                    rooms.advance(room_id), rooms.advance(room_id)
                )
                settled = [event for event in settlements if event]
                assert len(settled) == 1
                assert settled[0]["eventType"] == "lot.closed"
                assert settled[0]["data"]["roomComplete"] == (position == lot_count)
                if position < lot_count:
                    async with sessions.begin() as db:
                        await db.execute(
                            text(
                                "UPDATE rooms SET next_lot_at = clock_timestamp() - interval '1 millisecond' "
                                "WHERE id = :room_id"
                            ),
                            {"room_id": room_id},
                        )
                    opened = await rooms.advance(room_id)
                    assert opened["eventType"] == "lot.opened"

            final = (await rooms.sync(room_id, actor, None))[0]["state"]
            assert final["status"] == "COMPLETE"
            assert await rooms.advance(room_id) is None
            assert (await rooms.owned_solo_rooms(actor))[0]["status"] == "COMPLETE"
            positions = set()
            for seat in final["seats"]:
                roster = seat["squad"]
                assert len(roster) <= maximum
                assert all(
                    count <= role_limit
                    for count in Counter(p["role"] for p in roster).values()
                )
                assert int(seat["remainingMinor"]) == budget - sum(
                    int(p["priceMinor"]) for p in roster
                )
                assert int(seat["remainingMinor"]) >= 0
                for player in roster:
                    assert player["position"] not in positions
                    positions.add(player["position"])
            assert human_wins == 2
            assert len(final["seats"][0]["squad"]) == human_wins
            assert any(seat["bot"] and seat["squad"] for seat in final["seats"])
            assert final["lot"]["id"] != start["lotId"]
        finally:
            await engine.dispose()

    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(scenario())


def test_live_bot_bid_and_reconnect(settings):
    with app_client(settings) as client:
        amber = sign_in(client, "amber")
        room_id = write(
            client, "/api/v1/rooms", amber, {"editionId": "solo-sprint-v1"}
        ).json()["roomId"]
        with connect(client, room_id, amber) as ws:
            ws.send_json({"type": "room.resume", "lastAppliedSeq": None})
            initial = read_until(ws, "room.snapshot")
            read_until(ws, "sync.complete")
            assert len(initial["state"]["seats"]) == 10
            started = write(client, f"/api/v1/rooms/{room_id}/start", amber)
            assert started.status_code == 200
            assert read_until(ws, "room.event")["eventType"] == "room.started"
            accepted = read_until(ws, "room.event")
            assert (
                accepted["eventType"] == "bid.accepted"
                and accepted["data"]["leaderSeat"] > 1
            )
        with connect(client, room_id, amber) as ws:
            ws.send_json({"type": "room.resume", "lastAppliedSeq": initial["asOfSeq"]})
            assert read_until(ws, "room.event")["eventType"] == "room.started"
            assert read_until(ws, "room.event") == accepted
            read_until(ws, "sync.complete")
