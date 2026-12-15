"""Sync high-impact economic calendar events into the news_events table.

The local machine can reach the ForexFactory calendar reliably; cloud
providers often cannot. Syncing to the database lets the production API
enforce news blackouts without depending on external network access.

Run from apps/api:
    .venv/Scripts/python ../../services/execution/news_sync.py
"""

import asyncio
import os
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
for _p in (_REPO / "services", _REPO / "apps" / "api"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

_env = _REPO / "apps" / "api" / ".env"
if _env.exists():
    for _line in _env.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

import asyncpg  # noqa: E402
from execution.signal_executor import news  # noqa: E402

URL = os.environ.get("EXECUTOR_NEWS_URL", "https://nfs.faireconomy.media/ff_calendar_thisweek.json")
INTERVAL = 6 * 3600


async def sync_once(conn) -> int:
    events = await news.load_events(URL, {"High", "Medium"})
    if not events:
        return 0
    n = 0
    for ev in events:
        await conn.execute(
            """
            INSERT INTO news_events (currency, title, impact, event_time)
            VALUES ($1,$2,$3,$4) ON CONFLICT (currency, title, event_time) DO NOTHING
            """,
            ev["currency"], ev["title"], ev.get("impact", "High"), ev["time"],
        )
        n += 1
    return n


async def main():
    print("[news-sync] starting", flush=True)
    conn = None
    while True:
        n = 0
        try:
            if conn is None or conn.is_closed():
                dsn = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
                conn = await asyncpg.connect(dsn, statement_cache_size=0)
            n = await sync_once(conn)
            print(f"[news-sync] upserted {n} events", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"[news-sync] {e}", flush=True)
            if conn is not None and conn.is_closed():
                conn = None
        await asyncio.sleep(INTERVAL if n else 600)  # retry in 10min when the feed failed


if __name__ == "__main__":
    asyncio.run(main())
