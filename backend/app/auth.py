"""Yahoo sign-in, the stored Yahoo token, and who may use this app."""
import asyncio
import json
import os
import time

from fastapi import HTTPException, Request
from httpx_oauth.oauth2 import OAuth2

from app.config import IS_PROD, state_path

_AUTOMATION_DIR = os.path.join(os.path.dirname(__file__), '..', '..', 'automation')
TOKEN_FILE = state_path('token.json', _AUTOMATION_DIR)
OWNER_FILE = state_path('owner.json', _AUTOMATION_DIR)

# The demo user exists only outside production and never touches the real token.
MOCK_USER = "mock"
MOCK_TOKEN = {"access_token": "mock_access_token"}

PUBLIC_PATHS = {"/", "/api/v1/health"}

yahoo_client = OAuth2(
    client_id=os.getenv("YAHOO_CLIENT_ID", ""),
    client_secret=os.getenv("YAHOO_CLIENT_SECRET", ""),
    authorize_endpoint="https://api.login.yahoo.com/oauth2/request_auth",
    access_token_endpoint="https://api.login.yahoo.com/oauth2/get_token",
    refresh_token_endpoint="https://api.login.yahoo.com/oauth2/get_token",
    name="yahoo",
)
_refresh_lock = asyncio.Lock()


def _write_private(path: str, data: dict):
    """Write JSON readable only by the app's own user, replacing atomically."""
    tmp = f"{path}.tmp"
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as f:
        json.dump(data, f, indent=4)
    os.replace(tmp, path)


def _read(path: str) -> dict | None:
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def save_token(token: dict):
    _write_private(TOKEN_FILE, token)


async def get_valid_token() -> dict | None:
    """The owner's stored Yahoo token, refreshed when it is about to expire."""
    async with _refresh_lock:
        token = _read(TOKEN_FILE)
        if not token:
            return None
        if token.get("expires_at") and token["expires_at"] < time.time() + 60:
            try:
                token = await yahoo_client.refresh_token(token["refresh_token"])
                save_token(token)
            except Exception as e:
                print(f"Error refreshing Yahoo token: {e}")
                return None
        return token


def claim_owner(guid: str) -> bool:
    """The first Yahoo account to sign in owns this install; others are refused."""
    owner = _read(OWNER_FILE)
    if owner is None:
        _write_private(OWNER_FILE, {"guid": guid})
        return True
    return owner["guid"] == guid


def is_signed_in(request: Request) -> bool:
    user = request.session.get("user")
    if user == MOCK_USER:
        return not IS_PROD
    owner = _read(OWNER_FILE)
    return bool(user and owner and owner["guid"] == user)


async def require_login(request: Request):
    """App-wide guard: everything but sign-in and the health check needs a session."""
    path = request.url.path
    if path in PUBLIC_PATHS or path.startswith("/auth/"):
        return
    if not is_signed_in(request):
        raise HTTPException(status_code=401, detail="Please sign in with Yahoo.")


async def token_for(request: Request) -> dict:
    """Yahoo token for a signed-in request, or a 401 asking them to reconnect."""
    if request.session.get("user") == MOCK_USER:
        return MOCK_TOKEN
    token = await get_valid_token()
    if not token:
        raise HTTPException(status_code=401, detail="Yahoo connection expired. Please sign in again.")
    return token
