"""Build the licensed fresh-squad bundle from Cricsheet's public archives."""

import argparse
import csv
import gzip
import hashlib
import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from zipfile import ZipFile

from arena.strength import effective

CUTOFF = "2026-12-06"
INDIAN_DOMESTIC = {
    "Ranji Trophy", "Syed Mushtaq Ali Trophy", "Vijay Hazare Trophy",
}
BOWLER_WICKETS = {"bowled", "caught", "caught and bowled", "lbw", "stumped", "hit wicket"}
TOTAL_KEYS = (
    "battingInnings", "runs", "ballsFaced", "dismissals", "fours", "sixes",
    "bowlingInnings", "ballsBowled", "runsConceded", "wickets", "catches", "stumpings",
)


def games(path):
    with ZipFile(path) as archive:
        for entry in archive.infolist():
            if entry.filename.endswith(".json"):
                yield entry.filename, json.loads(archive.read(entry))


def observed_pool(path):
    names, teams = {}, defaultdict(set)
    match_count = 0
    for _, game in games(path):
        info = game["info"]
        if str(info["season"]) != "2026":
            continue
        match_count += 1
        for team, players in info["players"].items():
            for name in players:
                identifier = info["registry"]["people"][name]
                names[identifier] = name
                teams[identifier].add(team)
    if match_count != 74 or len(names) != 202:
        raise ValueError("Unexpected source coverage for the pinned 2026 IPL pool")
    return names, teams


def match_stats(game, pool):
    info = game["info"]
    registry = info["registry"]["people"]
    scores = defaultdict(lambda: [0] * len(TOTAL_KEYS))
    for players in info["players"].values():
        for name in players:
            if (identifier := registry[name]) in pool:
                scores[identifier]
    had_delivery = False
    for innings in game.get("innings", ()):
        if innings.get("super_over"):
            continue
        for over in innings.get("overs", ()):
            for delivery in over["deliveries"]:
                had_delivery = True
                runs = delivery["runs"]
                extras = delivery.get("extras", {})
                for key in ("batter", "non_striker"):
                    if (identifier := registry[delivery[key]]) not in pool:
                        continue
                    bat = scores[identifier]
                    bat[0] = 1
                    if key == "batter":
                        bat[1] += runs["batter"]
                        bat[2] += "wides" not in extras
                        if not runs.get("non_boundary"):
                            bat[4] += runs["batter"] == 4
                            bat[5] += runs["batter"] == 6
                bowler = registry[delivery["bowler"]]
                if bowler in pool:
                    bowl = scores[bowler]
                    bowl[6] = 1
                    bowl[7] += "wides" not in extras and "noballs" not in extras
                    bowl[8] += runs["total"] - sum(extras.get(key, 0) for key in ("byes", "legbyes", "penalty"))
                for wicket in delivery.get("wickets", ()):
                    kind = wicket["kind"]
                    if (out := registry[wicket["player_out"]]) in pool:
                        scores[out][0] = 1
                        scores[out][3] += kind not in {"retired hurt", "retired not out"}
                    if bowler in pool:
                        scores[bowler][9] += kind in BOWLER_WICKETS
                    if kind == "caught and bowled" and bowler in pool:
                        scores[bowler][10] += 1
                    elif kind in {"caught", "stumped"} and wicket.get("fielders"):
                        fielder = registry.get(wicket["fielders"][0].get("name"))
                        if fielder in pool:
                            scores[fielder][10 if kind == "caught" else 11] += 1
    return scores if had_delivery else {}


def coverage(path, pool):
    rows = defaultdict(list)
    national_teams = defaultdict(set)
    indian_domestic = set()
    for filename, game in games(path):
        info = game["info"]
        played = info["dates"][0]
        if played > CUTOFF or not pool.intersection(info["registry"]["people"].values()):
            continue
        event = (info.get("event") or {}).get("name")
        if info["team_type"] == "international" or event in INDIAN_DOMESTIC:
            for team, players in info["players"].items():
                ids = pool.intersection(info["registry"]["people"][name] for name in players)
                if info["team_type"] == "international":
                    for identifier in ids:
                        national_teams[identifier].add(team)
                elif event in INDIAN_DOMESTIC:
                    indian_domestic.update(ids)
        if (
            info["match_type"] in {"T20", "IT20"}
            and info.get("overs") == 20
            and info["balls_per_over"] == 6
        ):
            for identifier, values in match_stats(game, pool).items():
                rows[identifier].append((played, int(Path(filename).stem), values))
    return rows, national_teams, indian_domestic


def preferred_names(path, observed):
    aliases = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            if row["identifier"] in observed:
                aliases[row["identifier"]].append(row["name"])
    return {
        identifier: max(
            [name, *aliases[identifier]],
            key=lambda alias: (sum(len(part) > 2 for part in alias.split()), -len(alias)),
        )
        for identifier, name in observed.items()
    }


def aggregate(rows):
    return {
        "matchCount": len(rows),
        "firstMatch": rows[-1][0],
        "lastMatch": rows[0][0],
        **dict(zip(TOTAL_KEYS, map(sum, zip(*(row[2] for row in rows))), strict=True)),
    }


def rate(numerator, denominator):
    return round(numerator / denominator, 2) if denominator else None


def player_profile(
    identifier, name, teams, matches, national_teams, domestic, as_of,
):
    ordered = sorted(matches, reverse=True)
    overall, recent = aggregate(ordered), aggregate(ordered[:50])
    keeper = overall["stumpings"] > 0
    bowls_often = overall["bowlingInnings"] * 2 >= overall["matchCount"]
    bats_often = overall["ballsFaced"] >= 8 * overall["matchCount"]
    role = (
        "Wicketkeeper" if keeper else
        "All-rounder" if bowls_often and bats_often else
        "Bowler" if bowls_often else "Batter"
    )
    group = {"Wicketkeeper": "BAT", "Batter": "BAT", "All-rounder": "AR", "Bowler": "BOWL"}[role]
    country = next(iter(national_teams)) if len(national_teams) == 1 else None
    overseas = country != "India" and (bool(national_teams) or not domestic)
    eligibility = (
        "Indian national team" if country == "India" else
        "Overseas international" if national_teams else
        "Indian domestic record" if domestic else "Unverified · uses an overseas slot"
    )
    form = {
        "sample_match_count": recent["matchCount"],
        "sample_first_match": recent["firstMatch"],
        "sample_last_match": recent["lastMatch"],
        "batting_runs": recent["runs"],
        "batting_average": rate(recent["runs"], recent["dismissals"]),
        "batting_strike_rate": rate(100 * recent["runs"], recent["ballsFaced"]),
        "wickets": recent["wickets"],
        "bowling_economy": rate(6 * recent["runsConceded"], recent["ballsBowled"]),
        "fours": recent["fours"],
        "sixes": recent["sixes"],
        "credited_catches": recent["catches"],
        "credited_stumpings": recent["stumpings"],
    }
    stats = {"overall": overall, "recentTotals": recent}
    performance = max(effective(stats, as_of, False), effective(stats, as_of, True))
    rating = min(99, round(54 + 0.47 * performance))
    reserve = 30 if rating < 74 else 50 if rating < 82 else 75 if rating < 90 else 100
    return {
        "name": name, "role": role, "reserve": reserve, "rating": rating, "overseas": overseas,
        "info": {
            "recordId": identifier, "roleGroup": group, "keeper": keeper, "overseas": overseas,
            "country": country, "category": eligibility, "priorTeams": sorted(teams),
            "reserveSource": "Simulated base price · AuctionArena",
            "form": form, **stats,
        },
    }


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build(ipl, all_male, aliases, output):
    observed, teams = observed_pool(ipl)
    rows, national_teams, domestic = coverage(all_male, set(observed))
    names = preferred_names(aliases, observed)
    as_of = date.fromisoformat(max(row[0] for player_rows in rows.values() for row in player_rows))
    players = [
        player_profile(identifier, name, teams[identifier], rows[identifier], national_teams[identifier],
                       identifier in domestic, as_of)
        for identifier, name in names.items()
    ]
    players.sort(key=lambda player: (-player["rating"], player["name"].casefold(), player["info"]["recordId"]))
    manifest = {
        "statsThrough": as_of.isoformat(),
        "players": players,
        "sources": {
            "license": "ODC-By-1.0",
            "iplSha256": sha256(ipl),
            "allMaleSha256": sha256(all_male),
            "aliasesSha256": sha256(aliases),
        },
    }
    output.write_bytes(gzip.compress(json.dumps(manifest, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))
    print(f"{len(players)} players · {sum(not p['overseas'] for p in players)} domestic slots · "
          f"{sum(p['info']['keeper'] for p in players)} observed wicketkeepers · stats through {as_of}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("ipl", "all_male", "aliases", "output"):
        parser.add_argument(arg, type=Path)
    build(**vars(parser.parse_args()))
