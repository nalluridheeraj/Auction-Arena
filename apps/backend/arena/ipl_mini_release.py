"""Immutable factual Mini Auction snapshot authorized for the public preview."""

import gzip
import hashlib
import json
from collections import Counter
from functools import lru_cache
from pathlib import Path

from .ipl2027 import RULESET
from .ipl_fresh import install_season

PREFIX = "ipl-mini-2027-"
SHA256 = "5501c3559135a8c4124136134a8cbde0e21ecdc14131081293fe6c1a2f2928e9"


@lru_cache(maxsize=1)
def approved_season():
    with gzip.open(Path(__file__).with_name("ipl_mini_2027.json.gz"), "rb") as file:
        payload = file.read()
    if hashlib.sha256(payload).hexdigest() != SHA256:
        raise ValueError("Mini Auction snapshot checksum mismatch.")
    season = json.loads(payload)
    players, teams = season["players"], season["teams"]
    rosters = [p for t in teams for p in t["squad"]]
    ids = [p["info"]["recordId"] for p in players] + [p["recordId"] for p in rosters]
    if not (
        len(players) == 282 and len(teams) == 10 and len(rosters) == 184
        and len(set(ids)) == 466
        and sum(p["overseas"] for p in players) == 74
        and sum(p["overseas"] for p in rosters) == 55
        and sum(t["purse"] for t in teams) == 29560
        and all(len(t["squad"]) <= 25 and sum(p["overseas"] for p in t["squad"]) <= 8 for t in teams)
        and Counter(p["reserve"] for p in players) == {200: 25, 150: 7, 125: 2, 100: 16, 75: 26, 50: 6, 40: 4, 30: 196}
    ):
        raise ValueError("Mini Auction snapshot control totals mismatch.")
    return season


def install(db):
    edition = install_season(
        db, approved_season(), prefix=PREFIX,
        label="IPL 2027 Mini Auction", ruleset=RULESET,
    )
    # Preserve the established Mini Auction opening clock.
    from .database import Edition
    row = db.get(Edition, edition)
    row.duration_seconds = 16
    row.budget = max(t["purse"] for t in approved_season()["teams"])
    return edition
