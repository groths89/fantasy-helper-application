"""Cached access to the free MLB Stats API: player IDs and the weekly schedule."""
import datetime
import logging
import re
import threading
import time
import unicodedata

import httpx

from app.config import current_season

logger = logging.getLogger(__name__)

MLB_API = "https://statsapi.mlb.com/api/v1"

# Yahoo, FantasyPros and MLB disagree on a few abbreviations.
_TEAM_ALIASES = {
    "ARI": "AZ", "OAK": "ATH", "CHW": "CWS", "WAS": "WSH", "WSN": "WSH",
    "KCR": "KC", "SDP": "SD", "SFG": "SF", "TBR": "TB",
}

_cache: dict = {}
_lock = threading.Lock()


def normalize_team(abbr) -> str:
    abbr = str(abbr or "").upper().strip()
    return _TEAM_ALIASES.get(abbr, abbr)


def normalize_name(name) -> str:
    """'Ronald Acuña Jr.' -> 'ronald acuna'; also drops Yahoo's '(Batter)' suffix."""
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"\(.*?\)", " ", text)
    text = text.replace(".", "").replace("'", "").replace("’", "").replace("-", " ")
    text = re.sub(r"\b(jr|sr|ii|iii|iv)\b", " ", text)
    return " ".join(text.split())


def _cached(key, ttl, loader, empty):
    """Return a cached value; on failure serve the stale copy, else `empty`.

    Failures are cached for a minute so an MLB outage can't stall every request.
    """
    with _lock:
        hit = _cache.get(key)
        if hit and hit[0] > time.time():
            return hit[1]
        try:
            value = loader()
            _cache[key] = (time.time() + ttl, value)
        except Exception as e:
            logger.warning("MLB Stats API lookup %s failed: %s", key, e)
            value = hit[1] if hit else empty
            _cache[key] = (time.time() + 60, value)
        return value


def _get(path, **params):
    res = httpx.get(f"{MLB_API}{path}", params=params, timeout=10.0)
    res.raise_for_status()
    return res.json()


def _load_player_index():
    season = current_season()
    people = []
    # Early in the year the new season's list is short, so last season backs it up.
    for year in (season, season - 1):
        people.extend(_get("/sports/1/players", season=year).get("people", []))
    teams = {t["id"]: t["abbreviation"]
             for t in _get("/teams", sportId=1, season=season).get("teams", [])}
    index: dict = {}
    for p in people:
        entries = index.setdefault(normalize_name(p["fullName"]), {})
        # setdefault: the current season's team wins over last season's.
        entries.setdefault(p["id"], normalize_team(teams.get(p.get("currentTeam", {}).get("id"))))
    return index


def find_mlb_id(name, team=None):
    """MLBAM ID for a player name, or None when unknown or ambiguous."""
    index = _cached("players", 12 * 3600, _load_player_index, {})
    entries = index.get(normalize_name(name), {})
    if len(entries) == 1:
        return next(iter(entries))
    team = normalize_team(team)
    matches = [pid for pid, t in entries.items() if team and t == team]
    return matches[0] if len(matches) == 1 else None


def _parse_schedule(payload):
    games = []
    for day in payload.get("dates", []):
        for g in day.get("games", []):
            status = g.get("status", {})
            # A postponed game is listed again under its new date.
            if status.get("detailedState") in ("Postponed", "Cancelled", "Suspended"):
                continue
            home, away = g["teams"]["home"], g["teams"]["away"]
            lineups = g.get("lineups", {})
            for side, me, opp in (("home", home, away), ("away", away, home)):
                games.append({
                    "date": day["date"],
                    "game_pk": g["gamePk"],
                    "start": g.get("gameDate"),
                    "state": status.get("abstractGameState", "Preview"),
                    "team": normalize_team(me["team"].get("abbreviation")),
                    "opponent": normalize_team(opp["team"].get("abbreviation")),
                    "is_home": side == "home",
                    "probable": (me.get("probablePitcher") or {}).get("fullName"),
                    "opp_probable": (opp.get("probablePitcher") or {}).get("fullName"),
                    # Empty until the club posts its batting order.
                    "lineup": [normalize_name(p["fullName"]) for p in lineups.get(f"{side}Players", [])],
                })
    return games


def get_schedule(start: datetime.date, end: datetime.date):
    """One record per team per game between two dates (inclusive)."""
    return _cached(
        ("schedule", start, end), 300,
        lambda: _parse_schedule(_get(
            "/schedule", sportId=1, startDate=start.isoformat(), endDate=end.isoformat(),
            hydrate="team,probablePitcher,lineups")),
        None)


def _parse_player_stats(payload):
    """Traded players get one split per club plus a combined one, marked 'numTeams'."""
    out = {}
    for s in payload.get("stats", []):
        splits = s.get("splits")
        if splits:
            combined = next((x for x in splits if x.get("numTeams")), splits[0])
            out[(s["group"]["displayName"], s["type"]["displayName"])] = combined["stat"]
    return out


def fetch_player_stats(player_id, season):
    """{(group, type): stat line}, e.g. ('hitting', 'season')."""
    return _cached(
        ("stats", player_id, season), 3600,
        lambda: _parse_player_stats(_get(
            f"/people/{player_id}/stats", stats="season,expectedStatistics",
            group="hitting,pitching", season=season)),
        {})
