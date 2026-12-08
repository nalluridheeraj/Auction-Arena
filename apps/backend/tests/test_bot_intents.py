from dataclasses import replace

from test_bot_benchmark import fixture

from arena.auction import Bidder, Player, Rules, bid_error, next_price
from arena.bot_intents import (
    DEADLINE_BUFFER_MS,
    Intent,
    after_bid,
    bid_amount,
    next_intent,
    plan_lot,
)
from arena.bots import NATURAL_PROFILES


def simulate_rounds(rules, players, duration_ms, seed):
    bidders = [
        Bidder(
            seat, rules.budget, (), NATURAL_PROFILES[(seat - 2) % len(NATURAL_PROFILES)]
        )
        for seat in range(2, 11)
    ]
    times_by_lot = []
    seq = 0
    for position, player in enumerate(players, 1):
        times = []
        leader = amount = None
        intents = plan_lot(
            rules,
            player,
            bidders,
            len(players) - position + 1,
            seed,
            position,
            0,
            duration_ms,
        )
        assert len(intents) <= 4
        opt_in = {intent.seat for intent in intents}
        while (intent := next_intent(intents)) is not None:
            bidder = bidders[intent.seat - 2]
            price = bid_amount(rules, player, amount, intent, seed, seq)
            assert price <= intent.ceiling
            assert bid_error(rules, player, bidder, leader, amount, price) is None
            assert intent.seat in opt_in
            now = intent.due_ms
            assert 1200 <= now < duration_ms - DEADLINE_BUFFER_MS
            times.append(now)
            seq += 1
            intents = after_bid(
                intents,
                intent.seat,
                leader,
                next_price(player, price, rules),
                now,
                duration_ms,
                seed,
                seq,
            )
            leader, amount = intent.seat, price
        if leader is not None:
            winner = bidders[leader - 2]
            bidders[leader - 2] = replace(
                winner, purse=winner.purse - amount, squad=winner.squad + (player,)
            )
        times_by_lot.append(times)
    return bidders, times_by_lot


def test_lots_have_quiet_single_and_contested_bidding():
    rules, players, seconds = fixture()
    duration_ms = seconds * 1000
    gaps = []
    lots = []
    reached = total = 0
    for seed in range(100):
        bidders, times = simulate_rounds(rules, players, duration_ms, seed)
        reached += sum(len(bidder.squad) >= rules.min_roster for bidder in bidders)
        total += len(bidders)
        for bidder in bidders:
            assert bidder.purse >= 0
            assert len(bidder.squad) <= rules.max_roster
        acquired = [player.name for bidder in bidders for player in bidder.squad]
        assert len(acquired) == len(set(acquired))
        lots.extend(len(lot) for lot in times)
        gaps.extend(
            later - earlier for lot in times for earlier, later in zip(lot, lot[1:])
        )
    assert {0, 1}.issubset(lots)
    assert any(count >= 3 for count in lots)
    assert sum(count <= 3 for count in lots) >= len(lots) * 0.65
    assert len({gap // 200 for gap in gaps}) >= 8
    assert sum(gap >= 2200 for gap in gaps) >= len(gaps) * 0.25
    assert reached / total >= 0.95
    print(
        f"Deliberating bots reached {reached}/{total} roster targets across 100 full auctions."
    )


def test_counter_budget_and_independent_appointments():
    intents = [
        Intent(2, 200, 1800, 1),
        Intent(4, 300, 6200, 0),
        Intent(7, 110, 3400, 0),
    ]
    result = after_bid(intents, 2, None, 120, 1800, 12_000, 17, 1)
    assert result == [Intent(2, 200, None, 1), Intent(4, 300, 6200, 0)]
    result = after_bid(result, 1, 2, 140, 2500, 12_000, 17, 2)
    rival = next_intent(result)
    assert rival.seat == 2 and rival.counters_left == 0 and 4000 < rival.due_ms < 6200
    result = after_bid(result, 2, 1, 160, rival.due_ms, 12_000, 17, 3)
    result = after_bid(result, 1, 2, 180, rival.due_ms + 500, 12_000, 17, 4)
    assert all(intent.seat != 2 for intent in result)
    final = after_bid([Intent(2, 200, None, 1)], 1, 2, 100, 11_995, 12_000, 17, 5)
    assert final == []


def test_full_squads_leave_a_player_without_bids():
    rules = Rules(800, 10, 80, 1, 2, 1)
    player = Player("Fictional player", "Batter", 80, 86)
    bidders = [
        Bidder(seat, 400, (player, replace(player, role="Bowler")), NATURAL_PROFILES[0])
        for seat in range(2, 11)
    ]
    assert plan_lot(rules, player, bidders, 4, 12, 11, 0, 12_000) == []
