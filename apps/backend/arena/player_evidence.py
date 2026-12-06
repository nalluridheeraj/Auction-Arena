"""Attach only source-backed playing styles and covered T20 totals to a season."""

import csv
import re
import sqlite3
import unicodedata
from collections import defaultdict
from contextlib import closing


def normalize(name):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", ascii_name.lower())


def group_role(role):
    role = (role or "").lower().replace("-", "").replace(" ", "")
    if "wicketkeeper" in role:
        return "BAT", True
    if "allrounder" in role:
        return "AR", False
    if "bowler" in role:
        return "BOWL", False
    if "batter" in role or "batsman" in role:
        return "BAT", False
    return None, False


def playing_style(role, hand, bowling, source):
    group, keeper = group_role(role)
    hand_text = (hand or "").lower()
    hand = (
        "Right-hand bat"
        if hand_text == "rhb" or "right" in hand_text
        else "Left-hand bat"
        if hand_text == "lhb" or "left" in hand_text
        else None
    )
    bowling = (bowling or "").strip()
    if bowling.lower() in {"-", "none", "na", "n/a", "not applicable"}:
        bowling = ""
    description = bowling.lower()
    if any(
        term in description
        for term in ("orthodox", "wrist", "spin", "break", "chinaman")
    ):
        bowling_type = "Spin"
    elif any(term in description for term in ("fast", "medium", "pace", "seam")):
        bowling_type = "Pace"
    else:
        bowling_type = None
    return {
        "roleGroup": group,
        "keeper": keeper,
        "playingRole": role or None,
        "hand": hand,
        "bowling": bowling or None,
        "bowlingType": bowling_type,
        "profileSource": source,
    }


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def evidence(data, match_index, profiles, squad_profiles, reviewed):
    listings = defaultdict(list)
    by_person = defaultdict(list)
    for row in read_rows(squad_profiles):
        listings[normalize(row["name"])].append(row)
    for row in read_rows(profiles):
        if row["cricsheet_id"]:
            by_person[row["cricsheet_id"]].append(row)

    aggregates = {}
    with closing(
        sqlite3.connect(match_index.resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        for profile in data["players"]:
            person = profile["identity"]["cricsheet_id"]
            if not person:
                continue
            if stats := db.execute(
                """
                SELECT count(*), min(m.played), max(m.played),
                       sum(p.batted), sum(p.batting_runs), sum(p.balls_faced), sum(p.dismissals),
                       sum(p.bowled), sum(p.legal_balls), sum(p.conceded), sum(p.wickets)
                FROM player_match p JOIN matches m ON m.id=p.match_id
                WHERE p.person = ? AND m.played <= ?
            """,
                (person, data["metadata"]["source_review_date"]),
            ).fetchone():
                count = stats[0]
                if count != profile["t20_form"]["available_match_count"]:
                    raise ValueError("T20 match index differs from the dated snapshot")
                if count:
                    aggregates[profile["player_id"]] = dict(
                        zip(
                            (
                                "matchCount",
                                "firstMatch",
                                "lastMatch",
                                "battingInnings",
                                "runs",
                                "ballsFaced",
                                "dismissals",
                                "bowlingInnings",
                                "ballsBowled",
                                "runsConceded",
                                "wickets",
                            ),
                            stats,
                            strict=True,
                        )
                    )

    retained = {}
    for profile in data["players"]:
        if profile["preauction_status"] != "retained":
            continue
        key = profile["official_record_id"]
        if key in reviewed:
            retained[key] = playing_style(**reviewed[key])
            continue
        exact = listings[normalize(profile["official_name"])]
        cross = by_person.get(profile["identity"]["cricsheet_id"], [])
        # A unique full name in the previous IPL roster supports players who moved
        # franchises. Any conflicting numeric identity cancels that match.
        ids = {p["cricinfo_player_id"] for p in exact if p["cricinfo_player_id"]}
        corroborated = {p["cricinfo_id"] for p in cross if p["cricinfo_id"]}
        if len(ids) == 1 and (not corroborated or ids & corroborated):
            row = next(p for p in exact if p["cricinfo_player_id"] in ids)
            retained[key] = playing_style(
                row["role"], row["batting_style"], row["bowling_style"], row["url"]
            )
        elif len(corroborated) == 1:
            row = next(p for p in cross if p["cricinfo_id"] in corroborated)
            retained[key] = playing_style(
                row["playing_role"],
                row["batting_style"],
                row["bowling_style"],
                f"https://www.espncricinfo.com/cricketers/player-{row['cricinfo_id']}",
            )
    return aggregates, retained
