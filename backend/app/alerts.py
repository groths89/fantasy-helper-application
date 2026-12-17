"""Phone/Discord alerts when today's lineup can be improved.

This replaces the old auto-swap bot: Yahoo does not allow third-party apps to
change a roster, so the app tells you the moves in time for you to make them.
"""
import asyncio
import logging
import os

import httpx

from app.config import baseball_now
from app.logging_service import log_bot_event

logger = logging.getLogger(__name__)

NTFY_URL = os.getenv("NTFY_URL")                        # e.g. http://ntfy/lineup
NTFY_TOKEN = os.getenv("NTFY_TOKEN")                    # for a server that requires a login
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL")
CHECK_MINUTES = int(os.getenv("LINEUP_CHECK_MINUTES", "0"))  # 0 = scheduler off
ACTIVE_HOURS = range(10, 23)                            # Eastern time

_last_sent = None


def configured() -> bool:
    return bool(NTFY_URL or DISCORD_WEBHOOK_URL)


async def send(title: str, body: str, link: str | None = None):
    """Send to every configured channel. Raises if one rejects the message."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        if NTFY_URL:
            headers = {"Title": title, "Tags": "baseball"}
            if link:
                headers["Click"] = link
            if NTFY_TOKEN:
                headers["Authorization"] = f"Bearer {NTFY_TOKEN}"
            (await client.post(NTFY_URL, content=body.encode(), headers=headers)).raise_for_status()
        if DISCORD_WEBHOOK_URL:
            text = f"**{title}**\n{body}" + (f"\n{link}" if link else "")
            (await client.post(DISCORD_WEBHOOK_URL, json={"content": text[:2000]})).raise_for_status()


async def check_lineup(build_plan, force=False) -> dict:
    """Build today's plan, log it, and alert once per distinct set of moves."""
    global _last_sent
    plan = await build_plan()
    moves, gain = plan["moves"], round(plan["best_points"] - plan["current_points"], 1)
    if not moves:
        log_bot_event("INFO", "Lineup check: no changes needed.")
        return {"moves": 0, "alerted": False}

    body = "\n".join(f"{m['name']}: {m['from']} -> {m['to']} ({m['reason']})" for m in moves)
    log_bot_event("WARNING", f"Lineup check: {len(moves)} move(s) worth +{gain} pts.", {"moves": moves})

    signature = (plan["date"], tuple(sorted((m["name"], m["to"]) for m in moves)))
    if not configured() or (signature == _last_sent and not force):
        return {"moves": len(moves), "alerted": False}
    try:
        await send(f"Lineup: +{gain} pts available", body, plan.get("yahoo_url"))
    except httpx.HTTPError as e:
        # Log the type only: the exception text contains the private webhook URL.
        log_bot_event("ERROR", f"Alert could not be delivered ({type(e).__name__}).")
        return {"moves": len(moves), "alerted": False}
    _last_sent = signature
    log_bot_event("SUCCESS", "Alert sent.")
    return {"moves": len(moves), "alerted": True}


async def scheduler(build_plan):
    """Re-check through the day; lineups post a few hours before each game."""
    while True:
        if baseball_now().hour in ACTIVE_HOURS:
            try:
                await check_lineup(build_plan)
            except Exception as e:
                logger.exception("Scheduled lineup check failed")
                log_bot_event("ERROR", f"Lineup check failed ({type(e).__name__}).")
        await asyncio.sleep(CHECK_MINUTES * 60)
