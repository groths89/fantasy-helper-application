"""Turns season projections and the MLB schedule into this week's best moves.

Pure functions only (no network), so the maths can be unit tested.
"""
from app.mlb_data import normalize_name, normalize_team

INACTIVE_SLOTS = {"BN", "IL", "IL+", "DL", "NA"}
PITCHER_SLOTS = {"SP", "RP", "P"}
OUT_STATUSES = ("IL", "DL", "O", "NA", "SUSP")  # 'DTD' players may still play

AB_PER_GAME = 3.8
TEAM_GAMES = 162
LEAGUE_ERA = 4.10
UNCONFIRMED_START = 0.9   # a regular sits roughly one game in ten
MIN_STREAM_GAIN = 2.0     # points a one-week pickup must add to be worth a move


def is_out(player):
    return any(player.get("status", "").upper().startswith(s) for s in OUT_STATUSES)


def is_pitcher(player):
    if player.get("type"):
        return player["type"] == "P"
    return set(player.get("position", "").split(",")) <= PITCHER_SLOTS


class Projections:
    """Looks up per-game expected points by player name (and team, for namesakes)."""

    def __init__(self, df, points_engine):
        self.hitters, self.pitchers, self.era = {}, {}, {}
        for row in df.to_dict(orient="records"):
            name = normalize_name(row["name"])
            team = normalize_team(row.get("team"))
            if row.get("AB", 0) > 0:
                season = points_engine.calculate_hitter_points(row)
                games = min(TEAM_GAMES, max(1.0, row["AB"] / AB_PER_GAME))
                self._add(self.hitters, name, team, {"season": season, "per_game": season / games})
            if row.get("IP", 0) > 0:
                season = points_engine.calculate_pitcher_points(row)
                starts = row.get("GS", 0)
                games = max(1.0, row.get("G", 0), starts)
                self._add(self.pitchers, name, team, {
                    "season": season, "per_game": season / games,
                    "starts": starts, "games": games,
                    "starter": starts >= games / 2,
                })
                if row.get("ERA", 0) > 0:
                    self.era[name] = row["ERA"]

    @staticmethod
    def _add(table, name, team, value):
        table.setdefault(name, {})[team] = value

    def get(self, player):
        table = self.pitchers if is_pitcher(player) else self.hitters
        by_team = table.get(normalize_name(player["name"]), {})
        if len(by_team) == 1:  # tolerate trades since the projections were made
            return next(iter(by_team.values()))
        return by_team.get(normalize_team(player.get("team")))


def expected_points(player, game, proj):
    """Expected points for one player in one team game, plus the reason."""
    p = proj.get(player)
    if not p:
        return 0.0, "No projection"
    name = normalize_name(player["name"])

    if is_pitcher(player):
        if p["starter"]:
            if game["probable"]:
                if normalize_name(game["probable"]) == name:
                    return p["per_game"], "Probable starter"
                return 0.0, "Not starting"
            return p["per_game"] * p["starts"] / TEAM_GAMES, "Starter not announced"
        return p["per_game"] * p["games"] / TEAM_GAMES, "Bullpen"

    if game["lineup"]:
        if name not in game["lineup"]:
            return 0.0, "Not in lineup"
        chance, reason = 1.0, "In lineup"
    else:
        chance, reason = UNCONFIRMED_START, "Lineup not posted"
    # A tougher opposing starter trims hitters' value by up to 15%, and vice versa.
    era = proj.era.get(normalize_name(game["opp_probable"]), LEAGUE_ERA)
    matchup = min(1.15, max(0.85, era / LEAGUE_ERA))
    return p["per_game"] * chance * matchup, reason


def project(player, games, proj):
    """Sum a player's expected points over a list of team games."""
    if is_out(player):
        return {"points": 0.0, "reason": f"Out ({player['status']})", "games": 0, "starts": 0}
    points, reasons, starts = 0.0, [], 0
    for game in games:
        pts, reason = expected_points(player, game, proj)
        points += pts
        reasons.append(reason)
        starts += reason == "Probable starter"
    return {
        "points": round(points, 1),
        "reason": " / ".join(dict.fromkeys(reasons)) or "No game",
        "games": len(games),
        "starts": starts,
    }


def _assign(cost):
    """Hungarian algorithm: the column for each row at minimum total cost (rows <= cols)."""
    n, m = len(cost), len(cost[0])
    u, v, match, way = [0.0] * (n + 1), [0.0] * (m + 1), [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        match[0], j0 = i, 0
        minv, used = [float("inf")] * (m + 1), [False] * (m + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = match[j0], float("inf"), 0
            for j in range(1, m + 1):
                if used[j]:
                    continue
                cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                if cur < minv[j]:
                    minv[j], way[j] = cur, j0
                if minv[j] < delta:
                    delta, j1 = minv[j], j
            for j in range(m + 1):
                if used[j]:
                    u[match[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if match[j0] == 0:
                break
        while j0:
            match[j0] = match[way[j0]]
            j0 = way[j0]
    result = [0] * n
    for j in range(1, m + 1):
        if match[j]:
            result[match[j] - 1] = j - 1
    return result


def optimize_lineup(roster, slots):
    """Best legal lineup for today.

    Each roster entry needs 'points', 'locked', 'slot' and 'eligible'. Locked
    players (game under way) and anyone parked in an IL/NA slot stay put.
    """
    open_slots = [s for s, n in slots.items() if s not in INACTIVE_SLOTS for _ in range(n)]
    movable = []
    for p in roster:
        p["best_slot"] = p["slot"]
        if p["locked"] or p["slot"] in INACTIVE_SLOTS - {"BN"}:
            if p["slot"] in open_slots:
                open_slots.remove(p["slot"])
        else:
            movable.append(p)

    if movable and open_slots:
        illegal = 1e6
        cost = []
        for p in movable:
            row = []
            for s in open_slots:
                if s in p["eligible"]:
                    # The nudges keep equal-value players where they are, and
                    # fill empty slots, so only useful moves are suggested.
                    row.append(-(p["points"] + (0.02 if s == p["slot"] else 0.0)))
                else:
                    row.append(illegal)
            cost.append(row + [-0.01 if p["slot"] == "BN" else 0.0] * len(movable))
        for p, col in zip(movable, _assign(cost)):
            p["best_slot"] = open_slots[col] if col < len(open_slots) else "BN"

    def total(key):
        return round(sum(p["points"] for p in roster if p[key] not in INACTIVE_SLOTS), 1)

    return {
        "current_points": total("slot"),
        "best_points": total("best_slot"),
        "moves": [
            {"name": p["name"], "from": p["slot"], "to": p["best_slot"],
             "points": p["points"], "reason": p["reason"]}
            for p in sorted(roster, key=lambda x: -x["points"]) if p["slot"] != p["best_slot"]
        ],
    }


def waiver_suggestions(roster, free_agents, limit=8):
    """Pair available players with a sensible drop.

    Entries need 'week_points' and 'season_points'. An 'upgrade' beats the
    dropped player all season; a 'stream' only wins this week, so it may only
    cost one of your least valuable third.
    """
    suggestions = []
    for want_pitchers in (False, True):
        mine = sorted(
            (p for p in roster if is_pitcher(p) == want_pitchers
             and p["slot"] not in INACTIVE_SLOTS - {"BN"}
             # Never suggest dropping someone injured or that we can't value.
             and not is_out(p) and p["season_points"] is not None),
            key=lambda p: p["season_points"])
        expendable = mine[:max(1, len(mine) // 3)]
        for fa in free_agents:
            if is_pitcher(fa) != want_pitchers or fa["season_points"] is None or is_out(fa):
                continue
            options = []
            for drop in expendable:
                gain = round(fa["week_points"] - drop["week_points"], 1)
                better_season = fa["season_points"] > drop["season_points"]
                if better_season and gain > 0:
                    options.append((gain, "upgrade", drop))
                elif gain >= MIN_STREAM_GAIN:
                    options.append((gain, "stream", drop))
            if options:
                gain, kind, drop = max(options, key=lambda o: o[0])
                suggestions.append({
                    "kind": kind, "gain": gain,
                    "add": {k: fa[k] for k in ("name", "team", "position", "week_points", "games", "starts")},
                    "drop": {k: drop[k] for k in ("name", "team", "position", "week_points")},
                })
    return sorted(suggestions, key=lambda s: -s["gain"])[:limit]
