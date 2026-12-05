from hashlib import blake2b

from .auction import Bidder, Player, Rules, bid_error, next_price

BOT_NAMES = (
    "Atlas",
    "Finch",
    "Meridian",
    "Juniper",
    "Onyx",
    "Comet",
    "Rook",
    "Vega",
    "Harbor",
)
BOT_PROFILES = ("balanced-v1", "value-v1", "coverage-v1")
NATURAL_PROFILES = ("balanced-v2", "value-v2", "coverage-v2")
PROFILE_BASE = dict(zip(NATURAL_PROFILES, BOT_PROFILES, strict=True))
REACTION_GUARD_SECONDS = 0.30


def roll(seed: int, state: int, seat: int) -> float:
    value = f"{seed}:{state}:{seat}".encode()
    return int.from_bytes(blake2b(value, digest_size=8).digest(), "big") / 2**64


def reaction_seconds(seed: int, state: int) -> float:
    return 0.8 + 0.75 * roll(seed, state, 0)


def willingness(
    rules: Rules, player: Player, bidder: Bidder, remaining_lots: int
) -> int:
    has_role = any(acquisition.role == player.role for acquisition in bidder.squad)
    missing = max(0, rules.min_roster - len(bidder.squad))
    profile = PROFILE_BASE.get(bidder.profile, bidder.profile)
    rating_weight, coverage_bonus = {
        "balanced-v1": (8, 16),
        "value-v1": (7, 4),
        "coverage-v1": (5, 42),
    }[profile]
    raw = player.reserve + max(0, player.rating - 62) * rating_weight
    if not has_role:
        raw += coverage_bonus
    if profile == "value-v1":
        raw += max(0, rules.reserve * 3 // 2 - player.reserve) + rules.increment
    if missing:
        initial_floor = 75 if profile == "balanced-v1" else 77
        if (
            profile != "coverage-v1"
            and remaining_lots > 4 * rules.max_roster + 4
            and player.rating < initial_floor
        ):
            return 0
        raw = max(raw, bidder.purse // missing // 2)
        if remaining_lots <= missing * 2 + 2:
            raw += rules.increment * 4
    elif profile == "coverage-v1":
        if has_role or player.rating < 85:
            return 0
        raw = min(raw, player.reserve + rules.increment * 2)
    else:
        # Save optional roster slots for strong candidates while the pool is deep.
        rating_floor = 91 + (3 if has_role else 0) if remaining_lots > 5 else 65
        if player.rating < rating_floor:
            return 0
        raw = max(raw, bidder.purse * 9 // 10)
    pace_cap = bidder.purse // (missing + 1)
    return max(player.reserve, min(raw, pace_cap))


def choose_bot(
    rules: Rules,
    player: Player,
    bidders: list[Bidder],
    leader: int | None,
    leading: int | None,
    remaining_lots: int,
    seed: int,
    state: int,
) -> Bidder | None:
    amount = next_price(player, leading, rules)
    candidates = []
    for bot in bidders:
        if bot.profile is None or bid_error(
            rules, player, bot, leader, leading, amount
        ):
            continue
        if willingness(rules, player, bot, remaining_lots) < amount:
            continue
        need = max(0, rules.min_roster - len(bot.squad))
        priority = need * 2 + (not any(p.role == player.role for p in bot.squad))
        candidates.append((priority + roll(seed, state, bot.seat), bot))
    return (
        max(candidates, key=lambda candidate: candidate[0])[1] if candidates else None
    )
