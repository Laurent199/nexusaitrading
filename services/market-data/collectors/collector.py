"""MT5 candle collector.

Polls the MT5 bridge for recent candles, validates them, and upserts into
Postgres `market_candles` (idempotent via the unique constraint).

Run with the apps/api virtualenv (has httpx + asyncpg):

    cd apps/api
    set -a && . ./.env && set +a        # Git Bash
    .venv/Scripts/python ../../services/market-data/collectors/collector.py

Environment:
    MT5_BRIDGE_URL   default http://localhost:9000
    MT5_BRIDGE_TOKEN bridge bearer token (if set on the bridge)
    DATABASE_URL     postgres(ql)://...  (asyncpg accepts postgresql://)
    COLLECT_SYMBOLS  comma-separated, default EUR/USD,GBP/USD,XAU/USD
    COLLECT_TIMEFRAMES comma-separated, default M1,M5,H1
    COLLECT_INTERVAL seconds between cycles, default 60
"""

import asyncio
import os
import sys
from datetime import datetime, timezone

import asyncpg
import httpx

BRIDGE_URL = os.environ.get("MT5_BRIDGE_URL", "http://localhost:9000").rstrip("/")
BRIDGE_TOKEN = os.environ.get("MT5_BRIDGE_TOKEN", "")
DATABASE_URL = os.environ.get("DATABASE_URL", "")
SYMBOLS = [s.strip() for s in os.environ.get("COLLECT_SYMBOLS", "EUR/USD,GBP/USD,XAU/USD").split(",")]
TIMEFRAMES = [t.strip() for t in os.environ.get("COLLECT_TIMEFRAMES", "M1,M5,H1").split(",")]
INTERVAL = int(os.environ.get("COLLECT_INTERVAL", "60"))
CANDLES_PER_TF = {"M1": 120, "M5": 120, "M15": 120, "M30": 120, "H1": 200, "H4": 200, "D1": 300}

HEADERS = {"Authorization": f"Bearer {BRIDGE_TOKEN}"} if BRIDGE_TOKEN else {}

UPSERT_SQL = """
INSERT INTO market_candles
    (instrument_id, source_id, timeframe, open_time, open, high, low, close, tick_volume)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
ON CONFLICT (instrument_id, source_id, timeframe, open_time) DO NOTHING
"""


def validate_batch(candles: list[dict], timeframe: str) -> tuple[bool, list[str]]:
    """Local copy of the validator logic (services aren't an importable package)."""
    issues = []
    tf_seconds = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}.get(
        timeframe.upper(), 300
    )
    candles = sorted(candles, key=lambda c: c["open_time"])
    if not candles:
        return False, ["empty batch"]
    last_open = candles[-1]["open_time"]
    if last_open.tzinfo is None:
        last_open = last_open.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - last_open).total_seconds()
    if age > 900 + tf_seconds:
        issues.append(f"stale: latest candle {int(age)}s old")
    prev = None
    for i, c in enumerate(candles):
        o, h, lo, cl = c["open"], c["high"], c["low"], c["close"]
        if not (lo <= min(o, cl) and max(o, cl) <= h):
            issues.append(f"bad OHLC at {i}")
        if prev is not None and (c["open_time"] - prev).total_seconds() > tf_seconds * 1.5:
            issues.append(f"gap at {i}")
        prev = c["open_time"]
    return (not issues, issues)


async def fetch_candles(client: httpx.AsyncClient, symbol: str, tf: str) -> list[dict]:
    resp = await client.get(
        f"{BRIDGE_URL}/candles/{symbol}/{tf}",
        params={"n": CANDLES_PER_TF.get(tf.upper(), 200)},
        headers=HEADERS,
    )
    resp.raise_for_status()
    return [
        {
            "open_time": datetime.fromtimestamp(c["time"], tz=timezone.utc),
            "open": c["open"],
            "high": c["high"],
            "low": c["low"],
            "close": c["close"],
            "tick_volume": c["tick_volume"],
        }
        for c in resp.json()["candles"]
    ]


async def resolve_ids(conn: asyncpg.Connection) -> dict:
    rows = await conn.fetch("SELECT id, symbol FROM instruments")
    src = await conn.fetchrow("SELECT id FROM data_sources WHERE name = 'mt5-bridge'")
    return {
        "instruments": {r["symbol"]: r["id"] for r in rows},
        "source_id": src["id"] if src else None,
    }


async def cycle(client: httpx.AsyncClient, conn: asyncpg.Connection, ids: dict) -> None:
    written = 0
    for symbol in SYMBOLS:
        inst_id = ids["instruments"].get(symbol)
        if inst_id is None or ids["source_id"] is None:
            print(f"[skip] unknown instrument/source for {symbol}")
            continue
        for tf in TIMEFRAMES:
            try:
                candles = await fetch_candles(client, symbol, tf)
            except Exception as e:  # bridge down / symbol missing on broker
                print(f"[warn] {symbol} {tf}: {e}")
                continue
            ok, issues = validate_batch(candles, tf)
            if not ok:
                print(f"[warn] {symbol} {tf} failed validation: {issues}")
                continue
            for c in candles:
                await conn.execute(
                    UPSERT_SQL,
                    inst_id, ids["source_id"], tf.upper(), c["open_time"],
                    c["open"], c["high"], c["low"], c["close"], c["tick_volume"],
                )
                written += 1
    print(f"[{datetime.now(timezone.utc).isoformat()}] upserted {written} candles")


async def main() -> None:
    if not DATABASE_URL:
        sys.exit("DATABASE_URL is not set")
    conn = await asyncpg.connect(DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://"))
    ids = await resolve_ids(conn)
    async with httpx.AsyncClient(timeout=30) as client:
        while True:
            try:
                await cycle(client, conn, ids)
            except Exception as e:
                print(f"[error] {e}")
            await asyncio.sleep(INTERVAL)


if __name__ == "__main__":
    asyncio.run(main())
