"""Nomination rounds for editions with a published opening order."""

from .auction import Bidder, bid_error
from .bot_intents import season_interest
from .bots import roll
from .catalog import Catalog


def opening(catalog: Catalog) -> dict | None:
    cutoff = catalog.rules.accelerated_after
    if cutoff is None:
        return None
    return {"stage": "opening", "order": list(range(1, cutoff + 1)), "pending": None}


def choices(catalog: Catalog, stage: str, sold: set[int]) -> list[dict]:
    start = catalog.rules.accelerated_after if stage == "accelerated" else 0
    return [
        {
            "position": index,
            "name": player.name,
            "role": player.role,
            "reserveMinor": str(player.reserve),
            "overseas": player.overseas,
            "setCode": player.info.get("setCode", ""),
            "country": player.info["country"],
        }
        for index, player in enumerate(catalog.players, 1)
        if index > start and index not in sold
    ]


def shortlist(
    catalog: Catalog,
    candidates: list[dict],
    selected: set[int],
    bots: list[Bidder],
    seed: int,
    stage: str,
) -> tuple[list[int], dict]:
    supporters = {}
    for bot in bots:
        remaining = catalog.rules.max_roster - len(bot.squad)
        ranked = []
        for candidate in candidates:
            index = candidate["position"]
            player = catalog.players[index - 1]
            if bid_error(catalog.rules, player, bot, None, None, player.reserve):
                continue
            draw = roll(
                seed,
                -index if stage == "accelerated" else -index - len(catalog.players),
                bot.seat,
            )
            ranked.append((season_interest(catalog.rules, player, bot, draw), index))
        limit = min(
            remaining,
            catalog.rules.bot_accelerated_nominations
            if stage == "accelerated"
            else catalog.rules.bot_recall_nominations,
        )
        for score, index in sorted(ranked, reverse=True)[:limit]:
            if score >= 0.8 or len(bot.squad) < catalog.rules.min_roster:
                supporters.setdefault(str(index), []).append(bot.seat)
    return sorted(selected | {int(key) for key in supporters}), supporters
