"""Read-only helpers for the Yahoo Fantasy API.

Yahoo does not grant write access to third-party apps, so nothing here changes
a roster: the app works out the moves and you make them in Yahoo.
"""
import asyncio
import logging

from app.mlb_data import normalize_team

logger = logging.getLogger(__name__)

BASE = "https://fantasysports.yahooapis.com/fantasy/v2"


# A 403 (unlike a 401) is about the app's permissions, so signing in again won't help.
NO_FANTASY_ACCESS = (
    "Yahoo is not letting this app read fantasy data. Check that the Yahoo developer app has "
    "Fantasy Sports (Read) permission and that Yahoo has approved its API access."
)


class YahooDataError(Exception):
    """Yahoo answered, but without the team or league we need."""


def flatten(resource):
    """Yahoo's [{'a': 1}, {'b': 2}] -> {'a': 1, 'b': 2}."""
    if not isinstance(resource, list):
        return resource if isinstance(resource, dict) else {}
    out = {}
    for item in resource:
        if isinstance(item, dict):
            out.update(item)
    return out


def numbered(collection):
    """Yield the items of Yahoo's {'0': ..., '1': ..., 'count': n} collections."""
    if isinstance(collection, dict):
        for i in range(int(collection.get("count", 0) or 0)):
            if str(i) in collection:
                yield collection[str(i)]


async def _get(client, path):
    res = await client.get(f"{BASE}/{path}")
    if res.is_error:
        logger.error("Yahoo returned %s for %s: %s", res.status_code, path, res.text[:500])
    res.raise_for_status()
    return res.json()["fantasy_content"]


def league_key_of(team_key: str) -> str:
    return team_key.split(".t.")[0]


async def discover_team_key(client) -> str:
    """The user's team in Yahoo's current MLB season ('mlb' is always the latest)."""
    content = await _get(client, "users;use_login=1/games;game_keys=mlb/teams")
    try:
        teams = content["users"]["0"]["user"][1]["games"]["0"]["game"][1]["teams"]
        return flatten(next(numbered(teams))["team"][0])["team_key"]
    except (KeyError, IndexError, TypeError, StopIteration):
        raise YahooDataError("No team found in Yahoo's current MLB fantasy season.")


async def fetch_guid(client) -> str:
    content = await _get(client, "users;use_login=1")
    return flatten(content["users"]["0"]["user"])["guid"]


def parse_player(wrapper):
    meta = flatten(wrapper[0])
    slot = None
    for part in wrapper[1:]:
        if isinstance(part, dict) and "selected_position" in part:
            slot = flatten(part["selected_position"]).get("position")
    eligible = meta.get("eligible_positions") or []
    if isinstance(eligible, dict):
        eligible = [eligible]
    return {
        "player_key": meta.get("player_key"),
        "name": meta.get("name", {}).get("full", "Unknown"),
        "team": normalize_team(meta.get("editorial_team_abbr")),
        "position": meta.get("display_position") or "",
        "type": meta.get("position_type") or "",
        "status": meta.get("status") or "",
        "eligible": [e["position"] for e in eligible if isinstance(e, dict) and "position" in e],
        "slot": slot,
    }


async def fetch_roster(client, team_key, date=None):
    suffix = f";date={date.isoformat()}" if date else ""
    content = await _get(client, f"team/{team_key}/roster{suffix}")
    players = content["team"][1].get("roster", {}).get("0", {}).get("players", {})
    return [parse_player(p["player"]) for p in numbered(players)]


async def fetch_free_agents(client, league_key, per_type=50):
    """The most-owned available hitters and pitchers."""
    paths = [
        f"league/{league_key}/players;status=A;position={kind};sort=OR;start={start};count=25"
        for kind in ("B", "P") for start in range(0, per_type, 25)
    ]
    pages = await asyncio.gather(*(_get(client, p) for p in paths))
    found = {}
    for content in pages:
        for p in numbered(content["league"][1].get("players", {})):
            player = parse_player(p["player"])
            found[player["player_key"]] = player
    return list(found.values())


async def fetch_settings(client, league_key):
    content = await _get(client, f"league/{league_key}/settings")
    return parse_settings(content["league"])


# Our scoring engine's names for pitching stats that share a label with hitting.
_PITCHER_NAMES = {"H": "H_allowed", "BB": "BB_allowed", "HR": "HR_allowed", "SO": "K"}


def parse_settings(league):
    """Roster slots and, for points leagues, the exact scoring weights."""
    meta, settings = flatten(league[0]), flatten(league[1].get("settings", []))

    slots = {}
    for item in settings.get("roster_positions", []):
        rp = item.get("roster_position", {})
        if rp.get("position"):
            slots[rp["position"]] = int(rp.get("count", 0))

    labels = {}
    for item in settings.get("stat_categories", {}).get("stats", []):
        stat = item.get("stat", {})
        kind = stat.get("position_type")
        if not kind:
            types = stat.get("stat_position_types") or [{}]
            kind = flatten(types[0].get("stat_position_type", {})).get("position_type")
        labels[str(stat.get("stat_id"))] = (kind, stat.get("display_name") or stat.get("abbr"))

    weights = {"hitter": {}, "pitcher": {}}
    for item in (settings.get("stat_modifiers") or {}).get("stats", []):
        stat = item.get("stat", {})
        kind, label = labels.get(str(stat.get("stat_id")), (None, None))
        if not label:
            continue
        if kind == "P":
            weights["pitcher"][_PITCHER_NAMES.get(label, label)] = float(stat["value"])
        else:
            weights["hitter"]["K" if label == "SO" else label] = float(stat["value"])

    return {
        "num_teams": int(meta.get("num_teams") or 0) or None,
        "slots": slots,
        # None for category leagues, which have no point values.
        "scoring": weights if weights["hitter"] or weights["pitcher"] else None,
    }


async def fetch_week_end(client, team_key, today):
    """Last day of the current matchup week, or None between matchups."""
    content = await _get(client, f"team/{team_key}/matchups")
    for m in numbered(content["team"][1].get("matchups", {})):
        matchup = m.get("matchup", {})
        start, end = matchup.get("week_start"), matchup.get("week_end")
        if start and end and start <= today.isoformat() <= end:
            return end
    return None
