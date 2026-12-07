from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .auction import Player, Rules
from .database import Athlete, Edition


@dataclass(frozen=True)
class Catalog:
    edition: Edition
    rules: Rules
    players: tuple[Player, ...]
    teams: dict[str, dict] = field(default_factory=dict)
    unit: str = "credits"
    as_of: str | None = None
    scoring: dict | None = None
    variant: str | None = None
    source: str | None = None

    def retained(self, code: str | None) -> list[dict]:
        return self.teams[code]["squad"] if code else []

    def options(self) -> dict:
        if not self.teams:
            return {}
        return {
            "unit": self.unit,
            "variant": self.variant,
            "source": self.source,
            "asOf": self.as_of,
            "scored": self.scoring is not None,
            "classifiedRetained": sum(
                bool(p.get("roleGroup"))
                for t in self.teams.values()
                for p in t["squad"]
            ),
            "poolSize": len(self.players),
            "overseasLimit": self.rules.overseas_limit,
            "acceleratedAfter": self.rules.accelerated_after,
            "teams": [
                {
                    "code": t["code"],
                    "name": t["name"],
                    "purse": str(t["purse"]),
                    "size": len(t["squad"]),
                    "overseas": sum(p["overseas"] for p in t["squad"]),
                }
                for t in self.teams.values()
            ],
        }


# Only immutable, content-addressed imports are shared across transactions.
_seasons: dict[str, dict] = {}


async def get_catalog(db: AsyncSession, edition: Edition) -> Catalog:
    if edition.dataset_id.startswith("season-"):
        season = _seasons.get(edition.dataset_id)
        if season is None:
            season = await db.scalar(
                select(Edition.season).where(Edition.id == edition.id)
            )
            if len(_seasons) >= 8:
                _seasons.pop(next(iter(_seasons)))
            _seasons[edition.dataset_id] = season
        rules = Rules(
            edition.budget,
            edition.increment,
            edition.reserve,
            edition.min_roster,
            edition.max_roster,
            edition.role_limit,
            **season["rules"],
        )
        return Catalog(
            edition,
            rules,
            tuple(Player(**p) for p in season["players"]),
            {t["code"]: t for t in season["teams"]},
            season["unit"],
            season["asOf"],
            season.get("scoring"),
            season.get("variant"),
            season.get("source"),
        )
    athletes = (
        await db.scalars(
            select(Athlete)
            .where(Athlete.edition_id == edition.id)
            .order_by(Athlete.position)
        )
    ).all()
    players = tuple(
        Player(row.name, row.role, row.reserve, row.rating) for row in athletes
    )
    if not players:
        players = (Player(edition.athlete, edition.role, edition.reserve, 0),)
    return Catalog(
        edition,
        Rules(
            edition.budget,
            edition.increment,
            edition.reserve,
            edition.min_roster,
            edition.max_roster,
            edition.role_limit,
        ),
        players,
    )
