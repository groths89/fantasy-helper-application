import os
import sys
import tempfile

# Set before the app is imported so tests never touch the real token or settings.
os.environ["STATE_DIR"] = tempfile.mkdtemp(prefix="fantasy-tests-")
os.environ["LINEUP_CHECK_MINUTES"] = "0"
for key in ("ENVIRONMENT", "NTFY_URL", "NTFY_TOKEN", "DISCORD_WEBHOOK_URL", "YAHOO_TEAM_KEY"):
    os.environ[key] = ""
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from app import mlb_data  # noqa: E402

PLAYERS = {"tarik skubal": {669373: "DET"}, "aaron judge": {592450: "NYY"},
           "max muncy": {571970: "LAD", 691777: "ATH"}}


@pytest.fixture(autouse=True)
def offline_mlb(monkeypatch):
    """No network: a tiny player index, and a failure if a schedule is fetched."""
    def cached(key, ttl, loader, empty):
        if key == "players":
            return PLAYERS
        raise AssertionError(f"unexpected MLB call: {key}")
    monkeypatch.setattr(mlb_data, "_cached", cached)
