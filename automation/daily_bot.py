"""Run one lineup check from the command line.

The API runs this on a schedule by itself (LINEUP_CHECK_MINUTES); this script is
for trying it by hand or from cron. It only reports moves: Yahoo does not let
third-party apps change a roster.
"""
import asyncio
import os
import sys

_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
# 'app' sits in backend/ in the repo and directly under /app in the container.
sys.path[:0] = [_root, os.path.join(_root, 'backend')]

from app.alerts import check_lineup  # noqa: E402
from app.planner_routes import build_owner_plan  # noqa: E402

if __name__ == '__main__':
    print(asyncio.run(check_lineup(build_owner_plan)))
