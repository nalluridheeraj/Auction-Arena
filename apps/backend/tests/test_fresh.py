"""The separate fresh edition uses independent squads, budgets and an audited pool."""

from dataclasses import replace

import pytest

from arena.auction import Bidder, Player, Rules, bid_error
from arena.bot_intents import plan_lot
from arena.ipl_fresh import BUDGET, POLICY, build_season


def fixture():
    players = []
    for i in range(1, 578):
        refs = [f"mega2025:{i}"]
        if i <= 369:
            refs.append(f"auction2026:{i}")
        if i <= 259:
            refs.append(f"squads2026:profile-{i}")
        players.append(
            {
                "name": f"Player {i}",
                "role": "Batter",
                "reserve": 30,
                "rating": 0,
                "overseas": False,
                "info": {
                    "recordId": f"p{i}",
                    "overseas": False,
                    "listings": refs,
                    "form": None,
                },
            }
        )
    return {"statsThrough": "2026-06-01", "players": players, "sources": {}}


def test_ten_fresh_franchises_and_complete_pool():
    data = fixture()
    edition = build_season(data)
    assert len(edition["teams"]) == 10
    assert all(
        team["purse"] == BUDGET == 12000 and team["squad"] == []
        for team in edition["teams"]
    )
    assert len(edition["players"]) == 577
    assert edition["rules"]["overseas_limit"] == 8
    assert "overseas_fee_cap" not in edition["rules"]
    data["players"].pop()
    with pytest.raises(ValueError, match="missing"):
        build_season(data)


def test_fresh_bots_do_not_all_chase_every_player():
    rules = Rules(BUDGET, 5, 30, 18, 25, 25, **POLICY)
    player = Player("Test", "Batter", 200, 0, True, {"form": None})
    bidders = [Bidder(i, BUDGET, (), "balanced-v2") for i in range(2, 11)]
    plans = [
        plan_lot(rules, player, bidders, 577, seed, 1, 0, 12_000) for seed in range(40)
    ]
    assert any(0 < len(plan) < 6 for plan in plans)
    assert len({p.due_ms for plan in plans for p in plan}) > 20
    assert max(p.ceiling for plan in plans for p in plan) < 3000
    assert (
        bid_error(
            rules, player, replace(bidders[0], squad=(player,) * 8), None, None, 200
        )
        == "OVERSEAS_LIMIT"
    )
