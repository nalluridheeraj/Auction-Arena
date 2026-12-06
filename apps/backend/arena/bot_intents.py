from dataclasses import dataclass, replace

from .auction import Bidder, Player, Rules, bid_error, next_price
from .bots import roll, willingness

DEADLINE_BUFFER_MS = 350


@dataclass(frozen=True)
class Intent:
    seat: int
    ceiling: int
    due_ms: int | None
    counters_left: int


def _form_signal(rules: Rules, player: Player) -> float:
    form = player.info.get("form")
    quality = min(1.0, player.reserve / (6 * rules.reserve))
    if form:
        games = form["sample_match_count"]
        batting = form["batting_runs"] / games / 35
        bowling = form["wickets"] / games / 1.6
        weight = min(0.55, games / 60)
        quality = quality * (1 - weight) + min(1, max(batting, bowling)) * weight
    return quality


def season_interest(rules: Rules, player: Player, bidder: Bidder, draw: float) -> float:
    """Estimate interest privately from covered form, role depth and team preferences."""
    quality = _form_signal(rules, player)
    depth = 0
    for member in bidder.squad:
        if member.role == player.role:
            depth += 1
        elif member.info and (stats := member.info.get("form")):
            games = stats["sample_match_count"]
            if player.role == "Batter" and stats["batting_runs"] >= 18 * games:
                depth += 1
            if player.role == "Bowler" and stats["wickets"] >= games:
                depth += 1
    profile = bidder.profile or ""
    need = max(0, rules.min_roster - len(bidder.squad))
    balance = 0.055 if profile.startswith("coverage") else 0.028
    value = (
        0.09
        if profile.startswith("value") and player.reserve <= 2 * rules.reserve
        else 0
    )
    return draw + quality * 0.55 + min(need, 4) * 0.07 + value - min(depth, 5) * balance


def season_plans(
    rules, player, bidders, seed, position, opened_ms, deadline_ms, supporters
):
    plans = []
    fresh_candidates = []
    duration = deadline_ms - opened_ms
    for bidder in bidders:
        if not bidder.profile or bid_error(
            rules, player, bidder, None, None, player.reserve
        ):
            continue
        seat = bidder.seat
        interest = season_interest(
            rules, player, bidder, roll(seed, position * 11, seat)
        )
        nominated = seat in supporters
        if not nominated and interest < 0.96:
            continue
        remaining = max(0, rules.min_roster - len(bidder.squad) - 1)
        available = bidder.purse - remaining * rules.reserve
        appetite = roll(seed, position * 11 + 1, seat)
        # A franchise can stretch for a priority signing, then becomes more
        # selective as its discretionary purse shrinks. Never spend reserved slots.
        quality = _form_signal(rules, player)
        stretch = appetite**2 * min(1, interest)
        share = (0.04 + 0.68 * stretch) * (0.32 + quality)
        if bidder.profile.startswith("value"):
            share *= 0.78
        if rules.spread_bot_purse:
            # A full rebuild needs spending headroom across the starting XI.
            slots = max(4, rules.min_roster - len(bidder.squad))
            room_for_one = available * (2.0 + 2.2 * quality) / slots
            available = min(available, max(player.reserve, int(room_for_one)))
        ceiling = min(
            available, player.reserve + int((available - player.reserve) * share)
        )
        delay = roll(seed, position * 11 + 2, seat)
        due = opened_ms + int(duration * (0.12 + 0.60 * delay**1.6))
        counter_scale = 20 if rules.spread_bot_purse else 48
        counters = int((1 + counter_scale * stretch) * (0.45 + quality))
        intent = Intent(seat, ceiling, due, counters)
        if rules.spread_bot_purse:
            fresh_candidates.append((nominated, interest, intent))
        else:
            plans.append(intent)
    if rules.spread_bot_purse:
        draw = roll(seed, position * 11 + 3, 0)
        capacity = 1 + int(draw > 0.25) + int(draw > 0.68) + int(draw > 0.95)
        fresh_candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
        plans = [intent for _, _, intent in fresh_candidates[:capacity]]
    return plans


def plan_lot(
    rules: Rules,
    player: Player,
    bidders: list[Bidder],
    remaining_lots: int,
    seed: int,
    position: int,
    opened_ms: int,
    deadline_ms: int,
    supporters: tuple[int, ...] = (),
) -> list[Intent]:
    """Commit each interested team to its own first look at the lot."""
    if player.info is not None:
        return season_plans(
            rules, player, bidders, seed, position, opened_ms, deadline_ms, supporters
        )
    candidates = []
    for bidder in bidders:
        if bidder.profile is None or bid_error(
            rules, player, bidder, None, None, player.reserve
        ):
            continue
        needed = max(0, rules.min_roster - len(bidder.squad))
        ceiling = min(
            willingness(rules, player, bidder, remaining_lots),
            bidder.purse - max(0, needed - 1) * rules.reserve,
        )
        if ceiling < player.reserve:
            continue
        role_needed = not any(member.role == player.role for member in bidder.squad)
        interest = roll(seed, position * 8, bidder.seat)
        if not needed and not role_needed and player.rating < 88 and interest < 0.65:
            continue
        priority = 1.5 * needed + 0.6 * role_needed + 2 * interest
        candidates.append((priority, bidder, ceiling, needed))

    # Cheap lots may get one bidder. Stronger lots draw a few competing teams.
    draw = roll(seed, position * 8 + 1, 0)
    capacity = 1 + int(draw > 0.20) + int(draw > 0.62) + int(draw > 0.90)
    if player.rating >= 90:
        capacity = min(4, capacity + 1)

    planned = []
    duration = deadline_ms - opened_ms
    ranked = sorted(candidates, key=lambda candidate: candidate[0], reverse=True)
    for _, bidder, ceiling, needed in ranked[:capacity]:
        temperament = roll(seed, position * 8 + 2, bidder.seat)
        interest = roll(seed, position * 8 + 3, bidder.seat)
        fraction = 0.16 + temperament * 0.34
        if temperament > 0.82:
            fraction += 0.18
        due = opened_ms + max(1200, int(duration * fraction))
        if due >= deadline_ms - DEADLINE_BUFFER_MS:
            continue
        counters = int(interest > 0.53) + int(interest > 0.91 and player.rating >= 88)
        planned.append(Intent(bidder.seat, ceiling, due, counters))
    return planned


def after_bid(
    intents: list[Intent],
    bidder_seat: int,
    previous_leader: int | None,
    minimum_next: int,
    now_ms: int,
    deadline_ms: int,
    seed: int,
    sequence: int,
    variable_tempo: bool = False,
) -> list[Intent]:
    """Keep independent appointments and offer the displaced leader one decision."""
    plans = []
    for intent in intents:
        if intent.seat == bidder_seat:
            plans.append(replace(intent, due_ms=None))
            continue
        if intent.ceiling < minimum_next:
            continue
        roll_value = roll(seed, sequence, intent.seat)
        due = intent.due_ms
        counters = intent.counters_left
        if intent.seat == previous_leader:
            if not counters:
                continue
            if variable_tempo:
                # Quick replies while comfortable, more hesitation near the ceiling.
                pressure = minimum_next / intent.ceiling
                pause = 550 + int(3200 * roll_value**2.4 + 1200 * pressure**3)
                if pressure > 0.80 and roll(seed, -sequence, intent.seat) < 0.12:
                    continue
                due = now_ms + pause
            else:
                due = now_ms + 1550 + int(roll_value * 2100)
            counters -= 1
        elif due is not None:
            due = max(due, now_ms + 700 + int(roll_value * 850))
        if due is not None and due < deadline_ms - DEADLINE_BUFFER_MS:
            plans.append(replace(intent, due_ms=due, counters_left=counters))
    return plans


def next_intent(intents: list[Intent]) -> Intent | None:
    pending = (intent for intent in intents if intent.due_ms is not None)
    return min(pending, key=lambda intent: (intent.due_ms, intent.seat), default=None)


def bid_amount(
    rules: Rules,
    player: Player,
    leader_amount: int | None,
    intent: Intent,
    seed: int,
    sequence: int,
) -> int:
    minimum = next_price(player, leader_amount, rules)
    if rules.steps:
        return minimum
    comfortable = minimum + rules.increment * 3 <= intent.ceiling
    if comfortable and roll(seed, sequence * 2 + 1, intent.seat) > 0.84:
        return minimum + rules.increment
    return minimum
