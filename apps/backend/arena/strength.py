"""Explainable T20 roster ranking, independent of prices and franchise names."""

from datetime import date

METHOD = "t20-xi-v1"


def clamp(n):
    return max(0.0, min(100.0, n))


def score(value, low, high):
    return clamp(100 * (value - low) / (high - low))


def discipline(record, bowling):
    if not record:
        return None
    if bowling:
        balls = record["ballsBowled"]
        if not balls:
            return 0.0
        # Add a neutral prior of 72 legal balls. A short spell cannot dominate.
        wickets = 24 * (record["wickets"] + 3.6) / (balls + 72)
        economy = 6 * (record["runsConceded"] + 96) / (balls + 72)
        return 0.55 * score(wickets, 0.25, 2.25) + 0.45 * score(economy, 12, 5.5)
    balls = record["ballsFaced"]
    if not balls:
        return 0.0
    innings = record["battingInnings"]
    runs = (record["runs"] + 120) / (innings + 6)
    strike = 100 * (record["runs"] + 130) / (balls + 100)
    return 0.55 * score(runs, 5, 42) + 0.45 * score(strike, 95, 185)


def effective(player, as_of, bowling):
    overall = player.get("overall")
    recent = player.get("recentTotals")
    career_score = discipline(overall, bowling)
    if career_score is None:
        return 0.0
    recent_score = discipline(recent, bowling)
    if recent_score is None:
        return career_score
    days = max(0, (as_of - date.fromisoformat(recent["lastMatch"])).days)
    sample = recent["ballsBowled"] if bowling else recent["ballsFaced"]
    weight = 0.50 * min(1.0, sample / 300) * 365 / (365 + days)
    return (1 - weight) * career_score + weight * recent_score


def bowling_option(player):
    overall = player.get("overall") or {}
    return player.get("roleGroup") in {"AR", "BOWL"} or (
        overall.get("ballsBowled", 0) >= 72
        and overall.get("bowlingInnings", 0) >= 0.4 * overall["matchCount"]
    )


def select_xi(players, batting, bowling, overseas_limit):
    # State tracks six batting assignments (one keeper when available), five
    # bowling assignments and overseas players. Each player can fill one slot.
    states = {(0, 0, 0, False): (0.0, ())}
    for i, player in enumerate(players):
        updated = states.copy()
        for (bat, bowl, overseas, keeper), (total, selected) in states.items():
            os = overseas + int(player.get("overseas", False))
            if os > overseas_limit:
                continue
            options = []
            if bat < 6:
                options.append(
                    (
                        (bat + 1, bowl, os, keeper or player.get("keeper", False)),
                        batting[i] / 6,
                        "BAT",
                    )
                )
            if bowl < 5:
                options.append(((bat, bowl + 1, os, keeper), bowling[i] / 5, "BOWL"))
            for state, value, slot in options:
                candidate = total + value
                if state not in updated or candidate > updated[state][0]:
                    updated[state] = (candidate, (*selected, (i, slot)))
        states = updated
    eligible = list(states.items())
    _, (_, xi) = max(
        eligible, key=lambda row: (row[0][0] + row[0][1], row[0][3], row[1][0])
    )
    return xi


def evaluate(players, as_of, xi_overseas, squad_min, squad_max, squad_overseas):
    players = sorted(
        players, key=lambda p: (p["name"].casefold(), p.get("position", 0))
    )
    day = date.fromisoformat(as_of)
    batting = [effective(p, day, False) for p in players]
    bowling = [effective(p, day, True) if bowling_option(p) else 0.0 for p in players]
    xi = select_xi(players, batting, bowling, xi_overseas)
    chosen = {i for i, _ in xi}
    bat = sum(batting[i] for i, slot in xi if slot == "BAT") / 6
    bowl = sum(bowling[i] for i, slot in xi if slot == "BOWL") / 5
    keeper = any(players[i].get("keeper") and slot == "BAT" for i, slot in xi)
    bench = sorted(
        (max(batting[i], bowling[i]) for i in range(len(players)) if i not in chosen),
        reverse=True,
    )
    depth = sum(bench[:4]) / 4
    covered = sum(players[i].get("overall") is not None for i, _ in xi)
    qualified = (
        squad_min <= len(players) <= squad_max
        and sum(p.get("overseas", False) for p in players) <= squad_overseas
        and len(xi) == 11
        and keeper
        and covered > 0
    )
    strength = (0.45 * bat + 0.45 * bowl + 0.10 * depth) * (1 if keeper else 0.95)
    return {
        "strength": round(strength, 1),
        "batting": round(bat, 1),
        "bowling": round(bowl, 1),
        "depth": round(depth, 1),
        "eligible": qualified,
        "keeper": keeper,
        "squadSize": len(players),
        "covered": covered,
        "squadCovered": sum(p.get("overall") is not None for p in players),
        "xi": [
            {
                "name": players[i]["name"],
                "slot": slot,
                "overseas": bool(players[i].get("overseas")),
                "keeper": bool(players[i].get("keeper")) and slot == "BAT",
            }
            for i, slot in xi
        ],
    }
