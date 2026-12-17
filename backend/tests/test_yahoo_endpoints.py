"""Drives the Yahoo-backed endpoints with responses shaped like Yahoo's JSON."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app import auth, planner_routes
from app.config import baseball_today
from app.main import app

TODAY = baseball_today().isoformat()


def count(items):
    return {**{str(i): x for i, x in enumerate(items)}, "count": len(items)}


def p(pid, name, team, pos, eligible, slot=None, kind="B"):
    meta = [{"player_key": f"469.p.{pid}"}, {"player_id": str(pid)}, {"name": {"full": name}},
            {"editorial_team_abbr": team}, {"display_position": pos}, {"position_type": kind},
            {"headshot": {"url": "h"}}, {"eligible_positions": [{"position": e} for e in eligible]}]
    wrapper = [meta]
    if slot:
        wrapper.append({"selected_position": [{"coverage_type": "date"}, {"position": slot}]})
    return {"player": wrapper}


ROSTER = count([p(1, "Aaron Judge", "NYY", "OF", ["OF", "Util"], "BN"),
                p(2, "Max Muncy", "LAD", "3B", ["3B", "Util"], "Util"),
                p(3, "Tarik Skubal", "DET", "SP", ["SP", "P"], "P", "P")])


def team(n):
    return {"team": [[{"team_key": f"469.l.9.t.{n}"}, {"name": f"Team {n}"},
                      {"managers": [{"manager": {"nickname": f"M{n}"}}]}],
                     {"team_points": {"total": str(n)}, "team_standings": {
                         "rank": n, "outcome_totals": {"wins": 1, "losses": 0, "ties": 0}}}]}


def respond(url):
    path = str(url).split("/fantasy/v2/")[-1]
    if "statsapi.mlb.com" in path:
        side = {"home": {"team": {"abbreviation": "NYY"}}, "away": {"team": {"abbreviation": "DET"},
                "probablePitcher": {"fullName": "Tarik Skubal"}}}
        return {"dates": [{"games": [{"teams": side, "status": {"abstractGameState": "Preview"}}]}]}
    if path.startswith("users;use_login=1/games"):
        body = {"users": {"0": {"user": [{}, {"games": {"0": {"game": [{}, {"teams": count([team(1)])}]}}}]}}}
    elif "/draftresults" in path:
        body = {"league": [{}, {"draft_results": count([{"draft_result": {
            "pick": 1, "round": 1, "team_key": "469.l.9.t.1", "player_key": "469.p.1"}}])}]}
    elif "/players" in path:
        body = {"league": [{}, {"players": count([p(1, "Aaron Judge", "NYY", "OF", ["OF"])])}]}
    elif "/matchups" in path:
        body = {"team": [{}, {"matchups": count([{"matchup": {
            "week_start": TODAY, "week_end": TODAY, "0": {"teams": count([team(1), team(2)])}}}])}]}
    elif "/roster" in path:
        body = {"team": [{}, {"roster": {"0": {"players": ROSTER}}}]}
    elif "/settings" in path:
        body = {"league": [{"num_teams": 9}, {"settings": [{"roster_positions": [
            {"roster_position": {"position": s, "count": 1}} for s in ("OF", "Util", "P", "BN")]}]}]}
    elif "/standings" in path:
        body = {"league": [{}, {"standings": [{"teams": count([team(1), team(2)])}]}]}
    elif "/transactions" in path:
        body = {"league": [{}, {"transactions": []}]}
    else:
        body = {"team": [{}, {}]}
    return {"fantasy_content": body}


@pytest.fixture
def client(monkeypatch):
    async def get(self, url, **kw):
        return httpx.Response(200, json=respond(url), request=httpx.Request("GET", url))
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    metrics = {"patience_score": 50, "luck_delta": 0.0, "actual_stats": {"HR": 12.0}}
    looked_up = []
    monkeypatch.setattr("app.main.get_anti_tilt_metrics", lambda i: looked_up.append(i) or metrics)
    auth.save_token({"access_token": "x", "refresh_token": "y"})
    monkeypatch.setattr("app.auth.is_signed_in", lambda request: True)
    c = TestClient(app)
    c.looked_up = looked_up
    return c


def test_team_uses_mlb_ids_not_yahoo_ids(client):
    players = client.get("/api/v1/team").json()
    assert [x["name"] for x in players] == ["Aaron Judge", "Max Muncy", "Tarik Skubal"]
    assert client.looked_up == [592450, 571970, 669373]
    assert players[0]["HR"] == 12.0 and players[0]["proj_HR"] > 0


def test_dashboard_gives_start_sit_advice(client):
    body = client.get("/api/v1/dashboard").json()
    assert body["matchup"]["opponent_name"] == "Team 2"
    assert 0 < body["matchup"]["win_probability"] < 100
    assert 592450 in client.looked_up
    assert any("Aaron Judge" in r["message"] and r.get("player_id") == 592450
               for r in body["strategy"]["recommendations"])


def test_matchup_roster_has_eligibility_and_games(client):
    judge = client.get("/api/v1/matchup/details").json()["my_team"]["roster"][0]
    assert judge["eligible_positions"] == ["OF", "Util"] and judge["current_slot"] == "BN"
    assert judge["id"] == 592450 and judge["game"]["opponent"] == "DET"


def test_live_draft_picks_match_ranking_ids(client):
    pick = client.get("/api/v1/draft/live").json()[0]
    assert pick["player"]["id"] == 592450 and pick["by"] == "me"


def test_transactions(client):
    assert client.get("/api/v1/league/transactions").json() == []


def test_planner_end_to_end(client, monkeypatch):
    def schedule(start, end):
        base = {"date": TODAY, "state": "Preview", "is_home": True, "opponent": "DET",
                "probable": None, "opp_probable": None, "lineup": []}
        return [{**base, "team": "NYY", "lineup": ["aaron judge"]}]
    monkeypatch.setattr(planner_routes, "get_schedule", schedule)
    plan = client.get("/api/v1/planner").json()
    assert [(m["name"], m["to"]) for m in plan["moves"]] == [("Aaron Judge", "OF")]
    assert plan["yahoo_url"].endswith("/b1/9/1")


def test_planner_refuses_to_guess_without_a_schedule(client, monkeypatch):
    monkeypatch.setattr(planner_routes, "get_schedule", lambda s, e: None)
    assert client.get("/api/v1/planner").status_code == 503
