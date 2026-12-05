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


def plan_lot(
    rules: Rules,
    player: Player,
    bidders: list[Bidder],
    remaining_lots: int,
    seed: int,
    position: int,
    opened_ms: int,
    deadline_ms: int,
) -> list[Intent]:
    """Commit each interested team to its own first look at the lot."""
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
    comfortable = minimum + rules.increment * 3 <= intent.ceiling
    if comfortable and roll(seed, sequence * 2 + 1, intent.seat) > 0.84:
        return minimum + rules.increment
    return minimum
