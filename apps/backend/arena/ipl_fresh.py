"""Install a local fresh-squad edition built from audited IPL lists."""

import argparse
import hashlib
import json
import os
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from .database import Edition
from .strength import METHOD

BUDGET = 12_000
LABEL = "IPL Auction"
RULESET = "ipl-fresh-2026-v1"
TEAMS = {
    "CSK": "Chennai Super Kings",
    "DC": "Delhi Capitals",
    "GT": "Gujarat Titans",
    "KKR": "Kolkata Knight Riders",
    "LSG": "Lucknow Super Giants",
    "MI": "Mumbai Indians",
    "PBKS": "Punjab Kings",
    "RR": "Rajasthan Royals",
    "RCB": "Royal Challengers Bengaluru",
    "SRH": "Sunrisers Hyderabad",
}
POLICY = {
    "overseas_limit": 8,
    "steps": [[100, 10], [200, 20], [500, 25]],
    "extension_seconds": 5,
    "accelerated_after": 144,
    "accelerated_seconds": 8,
    "bot_accelerated_nominations": 16,
    "bot_recall_nominations": 10,
    "spread_bot_purse": True,
}


def build_season(data):
    as_of = date.fromisoformat(data["statsThrough"]).isoformat()
    players = data["players"]
    rows = {"mega2025": set(), "auction2026": set(), "squads2026": set()}
    identities = set()
    for player in players:
        info = player["info"]
        identity = info["recordId"]
        if (
            identity in identities
            or not player["name"]
            or type(player["overseas"]) is not bool
        ):
            raise ValueError("Duplicate identifier or invalid player")
        identities.add(identity)
        if not 30 <= player["reserve"] <= 200 or info["overseas"] != player["overseas"]:
            raise ValueError("Invalid reserve or overseas status")
        for reference in info["listings"]:
            source, row = reference.split(":", 1)
            if row in rows[source]:
                raise ValueError(f"Duplicate source row {reference}")
            rows[source].add(row)
    if (
        rows["mega2025"] != {str(n) for n in range(1, 578)}
        or rows["auction2026"] != {str(n) for n in range(1, 370)}
        or len(rows["squads2026"]) < 259
    ):
        raise ValueError(
            "Fresh auction manifest is missing official shortlist or squad rows"
        )
    return {
        "variant": "fresh",
        "teams": [
            {"code": code, "name": name, "purse": BUDGET, "squad": []}
            for code, name in TEAMS.items()
        ],
        "players": players,
        "rules": POLICY,
        "unit": "INR_LAKH",
        "asOf": as_of,
        "scoring": {"method": METHOD, "xiOverseas": 4},
        "sources": data["sources"],
    }


def season_digest(season):
    return hashlib.sha256(json.dumps(season, sort_keys=True).encode()).hexdigest()


def install_season(db, season, *, prefix, label, ruleset):
    digest = season_digest(season)
    edition_id = prefix + digest[:16]
    db.execute(text("SELECT pg_advisory_xact_lock(817309016)"))
    if db.get(Edition, edition_id) is None:
        first = season["players"][0]
        db.add(
            Edition(
                id=edition_id,
                label=label,
                athlete=first["name"],
                role=first["role"],
                budget=BUDGET,
                reserve=30,
                increment=5,
                duration_seconds=12,
                capacity=len(TEAMS),
                mode="solo",
                ruleset_id=ruleset,
                dataset_id="season-" + digest,
                min_roster=18,
                max_roster=25,
                role_limit=25,
                season=season,
            )
        )
    return edition_id


def install(db, data):
    return install_season(
        db, build_season(data), prefix="ipl-fresh-", label=LABEL, ruleset=RULESET
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    url = make_url(os.environ["ARENA_DATABASE_URL"])
    if url.host not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("Use a local research database.")
    with Session(create_engine(url)) as db, db.begin():
        edition = install(db, json.loads(args.manifest.read_text(encoding="utf-8")))
    print(f"Installed {edition}")
