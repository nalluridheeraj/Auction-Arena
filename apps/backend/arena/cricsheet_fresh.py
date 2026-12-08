"""Install the published Cricsheet edition without releasing research imports."""

import gzip
import json
from datetime import date
from functools import lru_cache
from pathlib import Path

from sqlalchemy import text

from .ipl_fresh import BUDGET, POLICY, TEAMS, install_season, season_digest
from .strength import METHOD

LABEL = "₹120 crore Fresh-Squad Auction"
PREFIX = "cricsheet-fresh-"
RULESET = "cricsheet-fresh-2026-v1"
IPL_ARCHIVE_SHA256 = "46ff2f5e41147510a55502e52ea8761b216a319974cad907d6ff2d8c2d4be495"


@lru_cache(maxsize=1)
def approved_season():
    with gzip.open(Path(__file__).with_name("cricsheet_fresh.json.gz"), "rt", encoding="utf-8") as file:
        manifest = json.load(file)
    players, sources = manifest["players"], manifest["sources"]
    if (
        len(players) != 202
        or len({p["info"]["recordId"] for p in players}) != 202
        or sum(not p["overseas"] for p in players) < 100
        or sources["license"] != "ODC-By-1.0"
        or sources["iplSha256"] != IPL_ARCHIVE_SHA256
        or any(
            p["reserve"] not in {30, 50, 75, 100}
            or p["overseas"] != p["info"]["overseas"]
            or not p["info"]["reserveSource"].startswith("Simulated base price")
            for p in players
        )
    ):
        raise ValueError("The bundled Cricsheet player manifest does not match its publication checks.")
    return {
        "variant": "fresh",
        "source": "cricsheet-2026",
        "teams": [
            {"code": code, "name": name, "purse": BUDGET, "squad": []}
            for code, name in TEAMS.items()
        ],
        "players": players,
        "rules": POLICY,
        "unit": "INR_LAKH",
        "asOf": date.fromisoformat(manifest["statsThrough"]).isoformat(),
        "scoring": {"method": METHOD, "xiOverseas": 4},
        "sources": sources,
    }


def install(db):
    return install_season(db, approved_season(), prefix=PREFIX, label=LABEL, ruleset=RULESET)


def check_research(connection):
    if not connection.scalar(text("""
        SELECT EXISTS (SELECT 1 FROM pg_attribute
          WHERE attrelid=to_regclass('editions') AND attname='season' AND NOT attisdropped)
    """)):
        return
    from .ipl_mini_release import PREFIX as MINI_PREFIX, approved_season as mini_season

    approved = {}
    for prefix, season in ((PREFIX, approved_season()), (MINI_PREFIX, mini_season())):
        digest = season_digest(season)
        approved[prefix + digest[:16]] = ("season-" + digest, season)
    rows = connection.execute(text("SELECT id, dataset_id, season FROM editions WHERE season IS NOT NULL"))
    if any(
        row.id not in approved or (row.dataset_id, row.season) != approved[row.id]
        for row in rows
    ):
        raise ValueError("The hosted preview accepts only fictional data and exact approved edition snapshots.")
