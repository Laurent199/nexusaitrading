"""One-time deep backfill from Twelve Data into market_candles.

Fetches up to ~5000 bars per symbol/timeframe (provider max) and upserts.
The regular collector keeps polling fresh candles; this just extends history.

Usage:
    cd apps/api
    set -a && . ./.env && set +a
    .venv/Scripts/python ../../services/market-data/collectors/backfill.py
"""

import asyncio
import os
import sys
from datetime import datetime, timezone

import asyncpg
import httpx

DATABASE_URL = os.environ.get("DATABASE_URL", "")
TD_API_KEY = os.environ.get("TWELVE_DATA_API_KEY", "")
SYMBOLS = ["EUR/USD", "GBP/USD", "USD/JPY", "XAU/USD"]
TIMEFRAMES = ["M5", "H1"]
OUTPUTSIZE = 5000

TD_INTERVALS = {"M5": "5min", "H1": "1h"}

UPSERT_SQL = """
INSERT INTO market_candles
    (instrument_id, source_id, timeframe, open_time, open, high, low, close, tick_volume)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
ON CONFLICT (instrument_id, source_id, timeframe, open_time) DO NOTHING
"""


async def main() -> None:
    if not DATABASE_URL or not TD_API_KEY:
        sys.exit("DATABASE_URL and TWELVE_DATA_API_KEY are required")
    conn = await asyncpg.connect(DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://"))

    inst = {r["symbol"]: r["id"] for r in await conn.fetch("SELECT id, symbol FROM instruments")}
    src = await conn.fetchval("SELECT id FROM data_sources WHERE name = 'twelve-data'")
    if src is None:
        sys.exit("data source 'twelve-data' missing — run collector once first")

    total = 0
    async with httpx.AsyncClient(timeout=60) as client:
        for symbol in SYMBOLS:
            if symbol not in inst:
                print(f"[skip] {symbol}: no instrument row")
                continue
            for tf in TIMEFRAMES:
                try:
                    resp = await client.get(
                        "https://api.twelvedata.com/time_series",
                        params={
                            "symbol": symbol,
                            "interval": TD_INTERVALS[tf],
                            "outputsize": OUTPUTSIZE,
                            "timezone": "UTC",
                            "apikey": TD_API_KEY,
                        },
                    )
                    data = resp.json()
                    if data.get("status") == "error":
                        print(f"[warn] {symbol} {tf}: {data.get('message')}")
                        continue
                    rows = [
                        (
                            inst[symbol], src, tf,
                            datetime.fromisoformat(v["datetime"]).replace(tzinfo=timezone.utc),
                            float(v["open"]), float(v["high"]),
                            float(v["low"]), float(v["close"]),
                            int(float(v.get("volume") or 0)),
                        )
                        for v in data.get("values", [])
                    ]
                    await conn.executemany(UPSERT_SQL, rows)
                    total += len(rows)
                    oldest = min(r[3] for r in rows) if rows else None
                    print(f"[ok] {symbol} {tf}: {len(rows)} candles from {oldest}", flush=True)
                    await asyncio.sleep(8)  # stay under 8 req/min free-tier limit
                except Exception as e:
                    print(f"[error] {symbol} {tf}: {e}", flush=True)
    await conn.close()
    print(f"done — {total} candle rows processed")


if __name__ == "__main__":
    asyncio.run(main())
