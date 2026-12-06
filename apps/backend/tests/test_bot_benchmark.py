import json
from dataclasses import replace
from pathlib import Path
from statistics import median

from arena.auction import Bidder, Player, Rules, bid_error, next_price
from arena.bots import (
    BOT_PROFILES,
    REACTION_GUARD_SECONDS,
    choose_bot,
    reaction_seconds,
    roll,
)

PACK = Path(__file__).parents[1] / "alembic" / "versions" / "solo_editions_v1.json"


def fixture():
    data = json.loads(PACK.read_text(encoding="utf-8"))
    config = data["editions"][0]
    rules = Rules(**{k: config[k] for k in Rules.__dataclass_fields__ if k in config})
    players = [Player(**payload) for payload in data["pools"][config["dataset_id"]]]
    return rules, players, config["duration_seconds"]


def simulate(rules, players, duration, seed, profile, tuned_seat):
    random_seat = 10 if tuned_seat == 1 else 1
    bidders = [
        Bidder(
            seat,
            rules.budget,
            (),
            None
            if seat == random_seat
            else (
                profile
                if seat == tuned_seat
                else BOT_PROFILES[(seat - 2) % len(BOT_PROFILES)]
            ),
        )
        for seat in range(1, 11)
    ]
    state = 0
    for index, player in enumerate(players, 1):
        leader = leading = None
        elapsed = 0.0
        random = bidders[random_seat - 1]
        random_cap = min(
            random.purse,
            player.reserve
            + int(
                roll(seed, index, random_seat) * max(0, random.purse - player.reserve)
            ),
        )
        while True:
            elapsed += reaction_seconds(seed, state)
            if elapsed + REACTION_GUARD_SECONDS >= duration:
                break
            amount = next_price(player, leading, rules)
            candidate = choose_bot(
                rules,
                player,
                bidders,
                leader,
                leading,
                len(players) - index + 1,
                seed,
                state,
            )
            if (
                amount <= random_cap
                and not bid_error(rules, player, random, leader, leading, amount)
                and (
                    candidate is None
                    or roll(seed, state, random_seat)
                    > roll(seed, state, candidate.seat)
                )
            ):
                candidate = random
            if candidate is None:
                break
            assert not bid_error(rules, player, candidate, leader, leading, amount)
            assert elapsed < duration
            leader, leading = candidate.seat, amount
            state += 1
        if leader is not None:
            winner = bidders[leader - 1]
            bidders[leader - 1] = replace(
                winner,
                purse=winner.purse - leading,
                squad=winner.squad + (player,),
            )
        state += 1
    return bidders[tuned_seat - 1], bidders[random_seat - 1], bidders


def score(bidder):
    return sum(player.rating for player in bidder.squad) + 8 * len(
        {p.role for p in bidder.squad}
    )


def test_seeded_bot_quality_and_invariants():
    rules, players, duration = fixture()
    completed = total = 0
    profiles = {}
    for profile in BOT_PROFILES[:2]:
        tuned_scores, random_scores = [], []
        for seed in range(250):
            for seat in (1, 10):
                tuned, random, bidders = simulate(
                    rules, players, duration, seed, profile, seat
                )
                rostered = [p.name for bidder in bidders for p in bidder.squad]
                assert len(rostered) == len(set(rostered))
                for bidder in bidders:
                    assert 0 <= bidder.purse <= rules.budget
                    assert len(bidder.squad) <= rules.max_roster
                    for role in {p.role for p in bidder.squad}:
                        assert (
                            sum(p.role == role for p in bidder.squad)
                            <= rules.role_limit
                        )
                    if bidder.profile:
                        total += 1
                        completed += len(bidder.squad) >= rules.min_roster
                tuned_scores.append(score(tuned))
                random_scores.append(score(random))
        profiles[profile] = (median(tuned_scores), median(random_scores))
    print(f"Roster completion {completed}/{total}. Mirrored median scores {profiles}.")
    assert completed / total >= 0.95, profiles
    assert all(tuned >= random * 1.10 for tuned, random in profiles.values()), profiles


def test_sparse_profiles_replay_and_reserve_rules():
    rules, players, _ = fixture()
    sparse = replace(players[0], rating=0)
    bot = Bidder(2, sparse.reserve + rules.reserve, (), "balanced-v1")
    assert choose_bot(rules, sparse, [bot], None, None, 2, 13, 2) == bot
    assert choose_bot(rules, sparse, [bot], None, None, 2, 13, 2) == bot
    low = replace(bot, purse=bot.purse - 1)
    assert (
        bid_error(rules, sparse, low, None, None, sparse.reserve)
        == "INSUFFICIENT_BUDGET"
    )
    full = replace(bot, squad=(sparse,) * rules.max_roster)
    assert bid_error(rules, sparse, full, None, None, sparse.reserve) == "ROSTER_LIMIT"
