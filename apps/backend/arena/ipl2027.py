"""Import the dated pre-auction research export into a local PostgreSQL database."""

import argparse
import hashlib
import json
import os
from collections import Counter
from pathlib import Path

from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from .database import Edition

RULESET = "ipl-mini-2027-sim-v1"
AUCTION_PURSE = 13000
POLICY = {
    "overseas_limit": 8,
    "steps": [[100, 10], [200, 20], [500, 25]],
    "extension_seconds": 6,
    "overseas_fee_cap": 1800,
    "accelerated_after": 87,
    "accelerated_seconds": 9,
}
FORM_KEYS = (
    "sample_match_count",
    "sample_first_match",
    "sample_last_match",
    "batting_runs",
    "batting_average",
    "batting_strike_rate",
    "wickets",
    "bowling_economy",
    "fours",
    "sixes",
    "credited_catches",
    "credited_stumpings",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def money(value):
    require(type(value) is int and value > 0, "Expected a positive integer in lakh")
    return value


def build_season(data):
    metadata = data["metadata"]
    require(
        metadata["season"] == 2027
        and metadata["currency"] == "INR"
        and metadata["monetary_unit"] == "lakh"
        and metadata["auction_result_status"] == "pending",
        "Expected an IPL 2027 pre-auction export in INR lakh",
    )
    profiles = {p["player_id"]: p for p in data["players"]}
    seen = set()

    def details(row):
        key = row["player_id"]
        profile = profiles[key]
        require(
            key not in seen
            and profile["official_record_id"] == row["record_id"]
            and profile["official_name"] == row["official_name"],
            "Duplicate or mismatched player",
        )
        seen.add(key)
        form = profile["t20_form"]
        count = form["sample_match_count"]
        require(
            type(row["overseas"]) is bool
            and 0 <= count <= 50
            and len({match["cricsheet_match_id"] for match in form["matches"]})
            == count,
            "Invalid eligibility or T20 coverage",
        )
        return {
            "recordId": row["record_id"],
            "overseas": row["overseas"],
            "form": {field: form[field] for field in FORM_KEYS} if count else None,
        }

    teams = []
    for team in data["teams"]:
        code = team["team_code"]
        squad = []
        for row in data["retained_rosters"]:
            if row["team_code"] == code:
                squad.append(
                    {
                        **details(row),
                        "position": -len(squad) - 1,
                        "name": row["official_name"],
                        "role": "Traded in" if row["traded_in"] else "Retained",
                        "retained": True,
                        "priceMinor": str(money(row["listed_salary_lakh"])),
                    }
                )
        purse = money(team["remaining_purse_lakh"])
        require(
            purse == AUCTION_PURSE - money(team["published_committed_lakh"]),
            f"Invalid published purse split for {code}",
        )
        overseas = sum(p["overseas"] for p in squad)
        require(
            len(squad) == team["preauction_players"] == 25 - team["open_slots"]
            and overseas == team["overseas_players"] == 8 - team["open_overseas_slots"]
            and 0 <= overseas <= 8
            and len(squad) <= 25,
            f"Invalid roster for {code}",
        )
        teams.append(
            {
                "code": code,
                "name": team["team_name"],
                "purse": purse,
                "squad": squad,
            }
        )

    players = []
    for position, row in enumerate(data["auction_pool"], 1):
        require(
            row["auction_order"] == position
            and row["overseas"] == (row["country"] != "India"),
            "Invalid auction order or eligibility",
        )
        info = {
            **details(row),
            "country": row["country"],
            "setCode": row["set_code"],
            "category": row["auction_category"],
            "hand": row["batting_hand"],
            "bowling": row["bowling_style_as_listed"],
            "iplMatches": row["ipl_count_listed"],
        }
        players.append(
            {
                "name": row["official_name"],
                "role": row["role"],
                "reserve": money(row["reserve_lakh"]),
                "rating": 0,
                "overseas": row["overseas"],
                "info": info,
            }
        )

    require(
        len(teams) == len({t["code"] for t in teams}) == 10
        and sum(len(t["squad"]) for t in teams) == 184
        and sum(p["overseas"] for t in teams for p in t["squad"]) == 55
        and sum(t["purse"] for t in teams) == 29560,
        "Team totals differ from the November 25 advisory",
    )
    require(
        len(players) == 282
        and sum(p["overseas"] for p in players) == 74
        and len(seen) == len(profiles) == len(data["players"]) == 466
        and Counter(p["reserve"] for p in players)
        == {200: 25, 150: 7, 125: 2, 100: 16, 75: 26, 50: 6, 40: 4, 30: 196},
        "Shortlist differs from the December 3 controls",
    )
    return {
        "teams": teams,
        "players": players,
        "rules": POLICY,
        "unit": "INR_LAKH",
        "asOf": metadata["source_review_date"],
        "sources": data["sources"],
        "attribution": metadata["attribution"],
    }


def install(db, data):
    season = build_season(data)
    digest = hashlib.sha256(json.dumps(season, sort_keys=True).encode()).hexdigest()
    edition_id = "ipl-2027-" + digest[:16]
    db.execute(text("SELECT pg_advisory_xact_lock(817309016)"))
    existing = db.scalar(select(Edition).where(Edition.id == edition_id))
    if existing:
        require(
            existing.dataset_id == "season-" + digest
            and existing.ruleset_id == RULESET,
            "Edition version conflict",
        )
        return edition_id
    first = season["players"][0]
    db.add(
        Edition(
            id=edition_id,
            label="IPL 2027",
            athlete=first["name"],
            role=first["role"],
            budget=max(t["purse"] for t in season["teams"]),
            reserve=30,
            increment=5,
            duration_seconds=16,
            capacity=10,
            mode="solo",
            ruleset_id=RULESET,
            dataset_id="season-" + digest,
            min_roster=18,
            max_roster=25,
            role_limit=25,
            season=season,
        )
    )
    return edition_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    url = make_url(os.environ["ARENA_DATABASE_URL"])
    require(
        url.host in {"127.0.0.1", "localhost", "::1"}, "Use a local research database"
    )
    with Session(create_engine(url)) as db, db.begin():
        edition_id = install(db, json.loads(args.snapshot.read_text(encoding="utf-8")))
    print(f"Installed {edition_id}")
