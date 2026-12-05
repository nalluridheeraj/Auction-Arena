from dataclasses import dataclass


@dataclass(frozen=True)
class Rules:
    budget: int
    increment: int
    reserve: int
    min_roster: int
    max_roster: int
    role_limit: int


@dataclass(frozen=True)
class Player:
    name: str
    role: str
    reserve: int
    rating: int


@dataclass(frozen=True)
class Bidder:
    seat: int
    purse: int
    squad: tuple[Player, ...]
    profile: str | None = None


def next_price(player: Player, leading: int | None, rules: Rules) -> int:
    return player.reserve if leading is None else leading + rules.increment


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
    if (amount - player.reserve) % rules.increment:
        return "INVALID_INCREMENT"
    if len(bidder.squad) >= rules.max_roster:
        return "ROSTER_LIMIT"
    if (
        sum(acquisition.role == player.role for acquisition in bidder.squad)
        >= rules.role_limit
    ):
        return "ROLE_LIMIT"
    slots_to_reserve = max(0, rules.min_roster - len(bidder.squad) - 1)
    if amount + slots_to_reserve * rules.reserve > bidder.purse:
        return "INSUFFICIENT_BUDGET"
    return None
