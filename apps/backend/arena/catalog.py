from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .auction import Player, Rules
from .database import Athlete, Edition


@dataclass(frozen=True)
class Catalog:
    edition: Edition
    rules: Rules
    players: tuple[Player, ...]


async def get_catalog(db: AsyncSession, edition: Edition) -> Catalog:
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
