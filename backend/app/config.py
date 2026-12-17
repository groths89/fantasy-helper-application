"""Environment-driven configuration shared by the API and the lineup checker."""
import datetime
import os
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

IS_PROD = os.getenv("ENVIRONMENT") == "production"

# In production the UI and API share one hostname; locally they use two ports.
if IS_PROD and not os.getenv("FRONTEND_URL"):
    raise RuntimeError("FRONTEND_URL must be set in production, e.g. https://fantasy.example.com")
FRONTEND_URL = (os.getenv("FRONTEND_URL") or "http://localhost:5173").rstrip("/")
YAHOO_REDIRECT_URI = os.getenv("YAHOO_REDIRECT_URI") or (
    f"{FRONTEND_URL if IS_PROD else 'http://localhost:8000'}/auth/yahoo/callback")

_APP_DIR = os.path.dirname(os.path.abspath(__file__))
BUNDLED_DATA_DIR = os.path.join(_APP_DIR, "data")

# Everything the app writes at runtime lives here. In Docker this is a mounted
# volume, so tokens, settings and uploaded projections survive a redeploy.
# Without STATE_DIR (local dev) the original in-repo locations are used.
STATE_DIR = os.getenv("STATE_DIR")

# MLB "game days" are US Eastern days. Servers run in UTC, where an evening
# game already falls on the next date.
BASEBALL_TZ = ZoneInfo("America/New_York")


def state_path(name: str, default_dir: str) -> str:
    """Where to write `name`: STATE_DIR when set, otherwise the legacy directory."""
    directory = STATE_DIR or default_dir
    os.makedirs(directory, exist_ok=True)
    return os.path.abspath(os.path.join(directory, name))


def data_file(name: str) -> str:
    """Where to read a data file: the user's uploaded copy, else the bundled one."""
    if STATE_DIR:
        override = os.path.join(STATE_DIR, name)
        if os.path.exists(override):
            return override
    return os.path.join(BUNDLED_DATA_DIR, name)


def baseball_now() -> datetime.datetime:
    return datetime.datetime.now(BASEBALL_TZ)


def baseball_today() -> datetime.date:
    return baseball_now().date()


def current_season() -> int:
    return baseball_today().year
