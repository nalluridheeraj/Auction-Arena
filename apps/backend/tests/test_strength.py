"""Synthetic inputs isolate model behavior from the local research package."""

from copy import deepcopy

from arena.strength import evaluate


def sample(runs=600, wickets=18, last="2026-11-01"):
    return {
        "matchCount": 20,
        "battingInnings": 20,
        "runs": runs,
        "ballsFaced": 420,
        "bowlingInnings": 16,
        "ballsBowled": 300,
        "wickets": wickets,
        "runsConceded": 355,
        "lastMatch": last,
    }


def squad():
    return [
        {
            "name": f"Test player {i}",
            "roleGroup": "AR",
            "keeper": i == 0,
            "overseas": 1 <= i <= 8,
            "overall": sample(750 if 1 <= i <= 8 else 450),
            "recentTotals": sample(700 if 1 <= i <= 8 else 430),
        }
        for i in range(20)
    ]


def rank(players):
    return evaluate(players, "2026-12-06", 4, 18, 25, 8)


def test_selected_xi_is_legal_balanced_and_deterministic():
    roster = squad()
    result = rank(roster)
    xi = result["xi"]
    assert result["eligible"] and result["covered"] == 11
    assert len(xi) == len({player["name"] for player in xi}) == 11
    assert sum(player["overseas"] for player in xi) <= 4
    assert sum(player["keeper"] for player in xi) == 1
    assert sum(player["slot"] == "BAT" for player in xi) == 6
    assert sum(player["slot"] == "BOWL" for player in xi) == 5
    assert rank(list(reversed(roster))) == result
    assert not rank(roster[:17])["eligible"]
    roster[-1]["overseas"] = True
    assert not rank(roster)["eligible"]


def test_recent_form_lifts_strength_and_missing_data_cannot_lift_it():
    base = squad()
    improved = deepcopy(base)
    for p in improved:
        p["recentTotals"] = sample(790, 30)
    stale = deepcopy(improved)
    for p in stale:
        p["recentTotals"]["lastMatch"] = "2022-11-01"
    assert rank(improved)["strength"] > rank(stale)["strength"] > rank(base)["strength"]
    for p in improved:
        p["overall"] = p["recentTotals"] = None
    unavailable = rank(improved)
    assert (
        unavailable["strength"] == 0
        and unavailable["covered"] == 0
        and not unavailable["eligible"]
    )
