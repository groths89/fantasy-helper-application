"""Weekly planner API: today's best lineup, the week ahead, and waiver pickups."""
import asyncio
import datetime
import os

import httpx
from fastapi import APIRouter, HTTPException, Request

from app import alerts, demo, yahoo
from app.auth import MOCK_TOKEN, get_valid_token, token_for
from app.config import baseball_today
from app.engine.planner import Projections, is_out, optimize_lineup, project, waiver_suggestions
from app.engine.points_calc import points_engine
from app.engine.projections import fetch_projections
from app.mlb_data import get_schedule

router = APIRouter(tags=["planner"])


def _client(token):
    return httpx.AsyncClient(
        headers={"Authorization": f"Bearer {token['access_token']}"},
        params={"format": "json"}, timeout=15.0)


def _sunday(today):
    return today + datetime.timedelta(days=6 - today.weekday())


async def _load(token):
    """Roster, slots, schedule and projections, for the real league or the demo."""
    today = baseball_today()
    df = await asyncio.to_thread(fetch_projections)
    proj = Projections(df, points_engine)
    if token is MOCK_TOKEN:
        data = demo.league(df, today, _sunday(today))
    else:
        async with _client(token) as client:
            team_key = os.getenv("YAHOO_TEAM_KEY") or await yahoo.discover_team_key(client)
            league_key = yahoo.league_key_of(team_key)
            roster, settings, week_end = await asyncio.gather(
                yahoo.fetch_roster(client, team_key, today),
                yahoo.fetch_settings(client, league_key),
                yahoo.fetch_week_end(client, team_key, today))
        end = datetime.date.fromisoformat(week_end) if week_end else _sunday(today)
        schedule = await asyncio.to_thread(get_schedule, today, end)
        if schedule is None:
            # Without a schedule everyone looks idle and every move would be wrong.
            raise HTTPException(status_code=503, detail="The MLB schedule is unavailable. Try again shortly.")
        league_id, team_id = team_key.split(".l.")[1].split(".t.")
        data = {
            "roster": roster, "slots": settings["slots"], "schedule": schedule, "week_end": end,
            "league_key": league_key,
            "yahoo_url": f"https://baseball.fantasysports.yahoo.com/b1/{league_id}/{team_id}",
        }
    data.update(today=today.isoformat(), proj=proj)
    return data


def _games_for(player, schedule):
    return [g for g in schedule if g["team"] == player["team"]]


def _add_week(players, data):
    """Attach rest-of-week and season value; games already under way don't count."""
    for p in players:
        games = [g for g in _games_for(p, data["schedule"]) if g["state"] == "Preview"]
        week = project(p, games, data["proj"])
        value = data["proj"].get(p)
        p.update(week_points=week["points"], games=week["games"], starts=week["starts"],
                 season_points=round(value["season"], 1) if value else None)


async def build_plan(token):
    data = await _load(token)
    roster = data["roster"]
    _add_week(roster, data)
    for p in roster:
        games = [g for g in _games_for(p, data["schedule"]) if g["date"] == data["today"]]
        today = project(p, games, data["proj"])
        p.update(points=today["points"], reason=today["reason"],
                 locked=any(g["state"] != "Preview" for g in games),
                 opponent=", ".join(("" if g["is_home"] else "@") + g["opponent"] for g in games),
                 out=is_out(p))
    result = optimize_lineup(roster, data["slots"])
    return {
        **result,
        "date": data["today"],
        "week_end": data["week_end"].isoformat(),
        "has_games": any(g["date"] == data["today"] for g in data["schedule"]),
        "yahoo_url": data["yahoo_url"],
        "demo": token is MOCK_TOKEN,
        "roster": sorted(roster, key=lambda p: -p["week_points"]),
    }


async def build_owner_plan():
    """The plan for the stored account; used by scheduled checks, with no browser."""
    token = await get_valid_token()
    if not token:
        raise yahoo.YahooDataError("Yahoo is not connected.")
    return await build_plan(token)


async def _yahoo_errors(coro):
    """Turn Yahoo failures into messages that say what to do."""
    try:
        return await coro
    except yahoo.YahooDataError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        if code == 403:
            raise HTTPException(status_code=403, detail=yahoo.NO_FANTASY_ACCESS)
        if code == 401:
            raise HTTPException(status_code=401, detail="Yahoo refused access. Please sign in again.")
        raise HTTPException(status_code=502, detail=f"Yahoo returned an error ({code}). Try again shortly.")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Could not reach Yahoo. Try again shortly.")


@router.get("/api/v1/planner")
async def get_plan(request: Request):
    return await _yahoo_errors(build_plan(await token_for(request)))


@router.get("/api/v1/planner/waivers")
async def get_waivers(request: Request):
    token = await token_for(request)

    async def load():
        data = await _load(token)
        if token is MOCK_TOKEN:
            free_agents = data["free_agents"]
        else:
            async with _client(token) as client:
                free_agents = await yahoo.fetch_free_agents(client, data["league_key"])
        _add_week(data["roster"], data)
        _add_week(free_agents, data)
        return {"suggestions": waiver_suggestions(data["roster"], free_agents),
                "week_end": data["week_end"].isoformat(), "considered": len(free_agents)}

    return await _yahoo_errors(load())


@router.post("/api/v1/settings/scoring/sync")
async def sync_scoring(request: Request):
    """Copy the league's exact point values from Yahoo."""
    token = await token_for(request)
    if token is MOCK_TOKEN:
        raise HTTPException(status_code=400, detail="The demo has no Yahoo league to sync from.")

    async def load():
        async with _client(token) as client:
            team_key = os.getenv("YAHOO_TEAM_KEY") or await yahoo.discover_team_key(client)
            return await yahoo.fetch_settings(client, yahoo.league_key_of(team_key))

    scoring = (await _yahoo_errors(load()))["scoring"]
    if not scoring:
        raise HTTPException(status_code=400, detail="This is a category league, so it has no point values to copy.")
    points_engine.apply_league_scoring(scoring)
    return {"hitter": points_engine.hitter_weights, "pitcher": points_engine.pitcher_weights}


@router.get("/api/v1/alerts")
async def alert_status():
    return {"configured": alerts.configured(), "check_minutes": alerts.CHECK_MINUTES}


@router.post("/api/v1/alerts/test")
async def test_alert():
    if not alerts.configured():
        raise HTTPException(status_code=400, detail="Set NTFY_URL or DISCORD_WEBHOOK_URL on the server first.")
    try:
        await alerts.send("Fantasy Helper", "Test alert: notifications are working.")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="The alert service rejected the message. Check NTFY_URL and NTFY_TOKEN, or DISCORD_WEBHOOK_URL, on the server.")
    return {"message": "Test alert sent."}


@router.post("/bot/run")
async def run_check(request: Request):
    """Run the lineup check now."""
    token = await token_for(request)
    return await _yahoo_errors(alerts.check_lineup(lambda: build_plan(token), force=True))
