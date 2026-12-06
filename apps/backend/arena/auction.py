from dataclasses import dataclass


@dataclass(frozen=True)
class Rules:
    budget: int
    increment: int
    reserve: int
    min_roster: int
    max_roster: int
    role_limit: int
    overseas_limit: int | None = None
    steps: tuple[tuple[int, int], ...] = ()
    extension_seconds: int = 0
    overseas_fee_cap: int | None = None
    accelerated_after: int | None = None
    accelerated_seconds: int = 0
    bot_accelerated_nominations: int = 4
    bot_recall_nominations: int = 2
    spread_bot_purse: bool = False


@dataclass(frozen=True)
class Player:
    name: str
    role: str
    reserve: int
    rating: int
    overseas: bool = False
    info: dict | None = None


@dataclass(frozen=True)
class Bidder:
    seat: int
    purse: int
    squad: tuple[Player, ...]
    profile: str | None = None


def next_price(player: Player, leading: int | None, rules: Rules) -> int:
    if leading is None:
        return player.reserve
    step = rules.increment
    for threshold, increment in rules.steps:
        if leading >= threshold:
            step = increment
    return leading + step


def bid_error(
    rules: Rules,
    player: Player,
    bidder: Bidder,
    leader: int | None,
    leading: int | None,
    amount: int,
) -> str | None:
    if bidder.seat == leader:
        return "ALREADY_LEADING"
    if amount < next_price(player, leading, rules):
        return "BID_TOO_LOW"
    if rules.steps and amount != next_price(player, leading, rules):
        return "INVALID_INCREMENT"
    if not rules.steps and (amount - player.reserve) % rules.increment:
        return "INVALID_INCREMENT"
    if len(bidder.squad) >= rules.max_roster:
        return "ROSTER_LIMIT"
    if (
        player.overseas
        and rules.overseas_limit is not None
        and sum(member.overseas for member in bidder.squad) >= rules.overseas_limit
    ):
        return "OVERSEAS_LIMIT"
    if (
        sum(acquisition.role == player.role for acquisition in bidder.squad)
        >= rules.role_limit
    ):
        return "ROLE_LIMIT"
    slots_to_reserve = max(0, rules.min_roster - len(bidder.squad) - 1)
    if amount + slots_to_reserve * rules.reserve > bidder.purse:
        return "INSUFFICIENT_BUDGET"
    return None
