"""A made-up league and schedule so the planner can be tried without Yahoo (dev only)."""
import datetime

from app.mlb_data import normalize_name, normalize_team

SLOTS = {"C": 1, "1B": 1, "2B": 1, "3B": 1, "SS": 1, "OF": 3, "Util": 1,
         "SP": 2, "RP": 2, "P": 2, "BN": 5, "IL": 2}


def _eligible(position, kind):
    parts = [p.strip() for p in position.split(",")]
    if kind == "P":
        return [p for p in parts if p in ("SP", "RP")] + ["P"]
    return list(dict.fromkeys(
        "OF" if p in ("LF", "CF", "RF") else p for p in parts if p not in ("SP", "RP", "DH"))) + ["Util"]


def _pool(df, kind):
    rows = df[df["IP"] > 0].sort_values("IP", ascending=False) if kind == "P" \
        else df[df["AB"] > 0].sort_values("AB", ascending=False)
    for r in rows.to_dict(orient="records"):
        if str(r.get("team")) in ("nan", "", "UNK"):
            continue
        yield {"player_key": f"demo.{kind}.{r['id']}", "name": r["name"], "team": normalize_team(r["team"]),
               "position": r["position"], "type": kind, "status": "",
               "eligible": _eligible(r["position"], kind), "slot": None}


def league(df, today, week_end):
    hitters, pitchers = list(_pool(df, "B")), list(_pool(df, "P"))
    relievers = [p for p in pitchers if p["position"] == "RP"]
    starters = [p for p in pitchers if p["position"] == "SP"]
    used, roster = set(), []

    def take(pool, slot, need, skip=0):
        for p in pool[skip:]:
            if p["player_key"] not in used and need in p["eligible"]:
                used.add(p["player_key"])
                roster.append({**p, "slot": slot})
                return

    for slot, n in SLOTS.items():
        for _ in range(n):
            if slot in ("BN", "IL"):
                continue
            pool = relievers if slot == "RP" else starters if slot in ("SP", "P") else hitters
            take(pool, slot, slot, skip=40)
    for pool, need in ((hitters, "Util"), (hitters, "OF"), (starters, "SP"), (starters, "SP"), (relievers, "RP")):
        take(pool, "BN", need, skip=10)
    free_agents = [p for p in hitters[60:110] + starters[30:70] + relievers[:15]
                   if p["player_key"] not in used]

    teams = sorted({p["team"] for p in hitters})
    rotation = {t: [p["name"] for p in starters if p["team"] == t][:5] for t in teams}
    batting = {t: [normalize_name(p["name"]) for p in hitters if p["team"] == t][:9] for t in teams}
    schedule, day, n = [], today, 0
    while day <= week_end:
        # Rotate opponents, with six teams idle each day.
        order = teams[n % len(teams):] + teams[:n % len(teams)]
        playing = order[:len(order) - 6]
        half = len(playing) // 2
        for a, b in zip(playing[:half], playing[half:]):
            probable = {t: (rotation[t][n % len(rotation[t])] if rotation[t] else None) for t in (a, b)}
            for me, opp, home in ((a, b, True), (b, a, False)):
                schedule.append({
                    "date": day.isoformat(), "game_pk": n, "start": f"{day}T23:05:00Z", "state": "Preview",
                    "team": me, "opponent": opp, "is_home": home,
                    "probable": probable[me], "opp_probable": probable[opp],
                    "lineup": batting[me] if day == today else [],
                })
        day, n = day + datetime.timedelta(days=1), n + 1
    return {"roster": roster, "slots": SLOTS, "schedule": schedule, "week_end": week_end,
            "free_agents": free_agents, "yahoo_url": "https://baseball.fantasysports.yahoo.com/"}
