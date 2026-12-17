import asyncio

import pytest
from fastapi.testclient import TestClient

from app import alerts, auth
from app.main import app


@pytest.fixture
def client():
    return TestClient(app, follow_redirects=False)


@pytest.fixture
def demo(client):
    client.get("/auth/yahoo/mock")
    return client


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/v1/dashboard"), ("GET", "/api/v1/planner"), ("GET", "/bot/logs"), ("POST", "/bot/run"),
    ("GET", "/api/v1/settings/scoring"), ("POST", "/api/v1/settings/scoring"),
    ("POST", "/api/v1/projections/upload/hitters"), ("GET", "/api/v1/draft/rankings")])
def test_everything_needs_sign_in(client, method, path):
    assert client.request(method, path).status_code == 401


def test_stored_token_does_not_sign_strangers_in(client):
    auth.save_token({"access_token": "x", "refresh_token": "y"})
    assert client.get("/auth/status").json() == {"is_connected": False}


def test_health_is_public(client):
    assert client.get("/api/v1/health").status_code == 200


def test_demo_login_is_off_in_production(client, monkeypatch):
    monkeypatch.setattr("app.main.is_prod", True)
    assert client.get("/auth/yahoo/mock").status_code == 404


def test_first_account_owns_the_install():
    assert auth.claim_owner("ME") and auth.claim_owner("ME") and not auth.claim_owner("OTHER")


def test_callback_rejects_a_forged_state(client):
    client.get("/auth/yahoo")
    assert client.get("/auth/yahoo/callback", params={"code": "c", "state": "wrong"}).status_code == 400


def test_rankings_use_the_configured_scoring(demo):
    from app.engine.points_calc import points_engine
    from app.engine.projections import fetch_projections
    row = next(p for p in demo.get("/api/v1/draft/rankings").json() if p["name"] == "Tarik Skubal")
    df = fetch_projections()
    expected = points_engine.calculate_pitcher_points(df[df["name"] == "Tarik Skubal"].iloc[0])
    assert row["total_points"] == expected


def test_demo_plan_and_waivers(demo):
    plan = demo.get("/api/v1/planner").json()
    assert plan["best_points"] > plan["current_points"] and plan["moves"]
    active = [p["best_slot"] for p in plan["roster"] if p["best_slot"] != "BN"]
    assert active.count("OF") <= 3 and active.count("C") <= 1
    waivers = demo.get("/api/v1/planner/waivers").json()
    assert waivers["considered"] > 50


def test_alert_sent_once_per_set_of_moves(monkeypatch):
    sent = []

    async def fake_send(*args):
        sent.append(args)
    monkeypatch.setattr(alerts, "NTFY_URL", "https://example.invalid/t")
    monkeypatch.setattr(alerts, "send", fake_send)
    monkeypatch.setattr(alerts, "_last_sent", None)

    async def plan():
        return {"date": "2026-07-07", "current_points": 1, "best_points": 5, "yahoo_url": "u",
                "moves": [{"name": "Hot", "from": "BN", "to": "OF", "points": 4, "reason": "In lineup"}]}
    assert asyncio.run(alerts.check_lineup(plan))["alerted"]
    assert not asyncio.run(alerts.check_lineup(plan))["alerted"]
    assert len(sent) == 1


def test_production_uses_one_hostname():
    """The Yahoo callback lives on the site's own host, and the cookie stays there."""
    import os
    import subprocess
    import sys
    env = {**os.environ, "ENVIRONMENT": "production", "SECRET_KEY": "k" * 64,
           "FRONTEND_URL": "https://fantasy.example.com/", "YAHOO_REDIRECT_URI": "",
           "YAHOO_CLIENT_ID": "id"}
    code = (
        "from fastapi.testclient import TestClient; from app.main import app;"
        "r = TestClient(app, base_url='https://fantasy.example.com').get('/auth/yahoo', follow_redirects=False);"
        "print(r.headers['location']); print(r.headers['set-cookie'].lower())"
    )
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True,
                         cwd=os.path.join(os.path.dirname(__file__), ".."), check=True).stdout
    location, cookie = out.strip().splitlines()[-2:]
    assert "redirect_uri=https%3A//fantasy.example.com/auth/yahoo/callback" in location
    assert "domain=" not in cookie and "secure" in cookie


def test_ntfy_alert_sends_token(monkeypatch):
    import httpx
    seen = []
    client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: seen.append(request) or httpx.Response(200))
    monkeypatch.setattr(alerts.httpx, "AsyncClient", lambda **kw: client(transport=transport, **kw))
    monkeypatch.setattr(alerts, "NTFY_URL", "http://ntfy/lineup")
    monkeypatch.setattr(alerts, "NTFY_TOKEN", "tk_test")
    monkeypatch.setattr(alerts, "DISCORD_WEBHOOK_URL", None)
    asyncio.run(alerts.send("Title", "Body", "https://example.com"))
    assert str(seen[0].url) == "http://ntfy/lineup"
    assert seen[0].headers["authorization"] == "Bearer tk_test"
    assert seen[0].content == b"Body"


def test_sign_in_explains_missing_fantasy_permission(monkeypatch):
    import httpx
    from urllib.parse import parse_qs, urlparse
    from fastapi.testclient import TestClient
    from app import main

    async def token(**kw):
        return {"access_token": "t"}

    async def refused(client):
        request = httpx.Request("GET", "https://yahoo.invalid")
        raise httpx.HTTPStatusError("no", request=request, response=httpx.Response(403, request=request))

    monkeypatch.setattr(main.yahoo_client, "get_access_token", token)
    monkeypatch.setattr(main.yahoo, "fetch_guid", refused)
    browser = TestClient(main.app)
    location = browser.get("/auth/yahoo", follow_redirects=False).headers["location"]
    state = parse_qs(urlparse(location).query)["state"][0]
    res = browser.get("/auth/yahoo/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert res.status_code == 403 and "Fantasy Sports (Read)" in res.json()["detail"]
