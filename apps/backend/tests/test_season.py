"""Small invented fixtures exercise the season path without distributing research data."""

import asyncio
from datetime import datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from arena.auction import Bidder, Player, Rules, bid_error, next_price
from arena.bot_intents import plan_lot
from arena.database import Edition
from arena.errors import ArenaError
from arena.identity import Identity
from arena.ipl2027 import POLICY
from arena.rooms import Rooms


def test_bid_steps_slots_and_bot_variation():
    rules = Rules(3000, 5, 30, 3, 25, 25, **POLICY)
    player = Player("Example", "Batter", 30, 0, True, {"form": None})
    assert [next_price(player, v, rules) for v in (None, 95, 100, 200, 500)] == [
        30,
        100,
        110,
        220,
        525,
    ]
    assert (
        bid_error(rules, player, Bidder(1, 3000, (player,) * 8), None, None, 30)
        == "OVERSEAS_LIMIT"
    )
    assert (
        bid_error(rules, player, Bidder(1, 89, ()), None, None, 30)
        == "INSUFFICIENT_BUDGET"
    )
    assert bid_error(rules, player, Bidder(1, 90, ()), None, None, 30) is None
    assert (
        bid_error(rules, player, Bidder(1, 3000, ()), None, None, 35)
        == "INVALID_INCREMENT"
    )
    domestic = Player("Domestic", "Bowler", 30, 0, False, {"form": None})
    assert (
        bid_error(rules, domestic, Bidder(1, 3000, (player,) * 8), None, None, 30)
        is None
    )
    assert (
        bid_error(rules, domestic, Bidder(1, 3000, (domestic,) * 25), None, None, 30)
        == "ROSTER_LIMIT"
    )
    bot = Bidder(2, 3000, (), "balanced-v2")
    plans = [
        plan_lot(rules, player, [bot], 10, seed, 1, 0, 16000) for seed in range(100)
    ]
    assert [] in plans and len({p[0].due_ms for p in plans if p}) > 10
    assert not plan_lot(
        rules,
        player,
        [Bidder(2, 3000, (player,) * 8, "balanced-v2")],
        10,
        1,
        1,
        0,
        16000,
        (2,),
    )


def test_rounds_and_recovery(settings):
    async def scenario():
        engine = create_async_engine(settings.database_url)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            identity, rooms = Identity(sessions, settings), Rooms(sessions)
            token = await identity.login("local", "amber", "Amber", None)
            actor = (await identity.account(token)).id
            retained = {
                "name": "Keeper",
                "role": "Retained",
                "position": -1,
                "retained": True,
                "priceMinor": "500",
                "overseas": True,
                "form": None,
            }
            retained_squad = [
                {**retained, "position": -index, "name": f"Retained {index}"}
                for index in range(1, 8)
            ]
            players = [
                {
                    "name": name,
                    "role": "Batter",
                    "reserve": 1900,
                    "rating": 0,
                    "overseas": True,
                    "info": {
                        "overseas": True,
                        "form": None,
                        "setCode": "T",
                        "country": "Example",
                    },
                }
                for name in ("First", "Second", "Third")
            ]
            season = {
                "unit": "INR_LAKH",
                "asOf": "test",
                "players": players,
                "rules": {**POLICY, "accelerated_after": 1},
                "teams": [
                    {"code": "B", "name": "Beta", "purse": 30, "squad": []},
                    {
                        "code": "A",
                        "name": "Alpha",
                        "purse": 3000,
                        "squad": retained_squad,
                    },
                ],
            }
            async with sessions.begin() as db:
                db.add(
                    Edition(
                        id="test-season",
                        label="Sample",
                        athlete="First",
                        role="Batter",
                        budget=3000,
                        reserve=30,
                        increment=5,
                        duration_seconds=16,
                        capacity=2,
                        mode="solo",
                        ruleset_id="sample",
                        dataset_id="season-" + uuid4().hex,
                        min_roster=1,
                        max_roster=25,
                        role_limit=25,
                        season=season,
                    )
                )
            with pytest.raises(ArenaError):
                await rooms.create(actor, uuid4(), "test-season", "X")
            created, _ = await rooms.create(actor, uuid4(), "test-season", "A")
            rid = UUID(created["roomId"])

            async def snapshot():
                return (await rooms.sync(rid, actor, None))[0]["state"]

            async def close():
                async with sessions.begin() as db:
                    await db.execute(
                        text(
                            "UPDATE auction_lots SET deadline=clock_timestamp()-interval '1 second' WHERE room_id=:id AND closed_at IS NULL"
                        ),
                        {"id": rid},
                    )
                results = await asyncio.gather(rooms.advance(rid), rooms.advance(rid))
                assert sum(r is not None for r in results) == 1

            first = await snapshot()
            assert first["seats"][0]["squad"] == retained_squad
            assert [s["remainingMinor"] for s in first["seats"]] == ["3000", "30"]
            await rooms.lobby_command(rid, actor, uuid4(), "start")
            lot = (await snapshot())["lot"]
            async with sessions.begin() as db:
                await db.execute(
                    text(
                        "UPDATE auction_lots SET deadline=clock_timestamp()+interval '4 seconds' WHERE room_id=:id"
                    ),
                    {"id": rid},
                )
            result, event = await rooms.bid(rid, actor, uuid4(), UUID(lot["id"]), 1900)
            assert result["status"] == "accepted"

            assert (
                datetime.fromisoformat(event["data"]["deadlineAt"])
                - datetime.fromisoformat(event["occurredAt"])
            ).total_seconds() == 6
            await close()
            pause = await snapshot()
            assert pause["pendingRound"] == "accelerated"
            assert [p["position"] for p in pause["candidates"]] == [2, 3]
            assert pause["seats"][0]["remainingMinor"] == "1100"
            assert pause["seats"][0]["squad"][7]["feeMinor"] == "1800"
            assert pause["seats"][0]["squad"][7]["feeExcessMinor"] == "100"
            cmd = uuid4()
            result, _ = await rooms.nominate(rid, actor, cmd, "accelerated", [3])
            assert await rooms.nominate(rid, actor, cmd, "accelerated", [3]) == (
                result,
                None,
            )
            third = (await snapshot())["lot"]
            assert third["athlete"] == "Third"
            result, event = await rooms.bid(
                rid, actor, uuid4(), UUID(third["id"]), 1900
            )
            assert result["code"] == "OVERSEAS_LIMIT" and event is None
            await close()
            assert (await snapshot())["pendingRound"] == "recall"
            with pytest.raises(ArenaError):
                await rooms.nominate(rid, actor, uuid4(), "recall", [1])
            await rooms.nominate(rid, actor, uuid4(), "recall", [2])
            assert (await snapshot())["lot"]["athlete"] == "Second"
            await close()
            final = await snapshot()
            assert final["status"] == "COMPLETE" and final["pendingRound"] is None
            assert final["seats"] == pause["seats"]
        finally:
            await engine.dispose()

    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(scenario())
