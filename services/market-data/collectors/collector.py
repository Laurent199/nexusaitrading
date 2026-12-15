"""NEXUS market-data collector.

Polls a market-data provider, validates candles, and upserts into Postgres
`market_candles` (idempotent via the unique constraint).

Providers (env COLLECT_PROVIDER):
    mt5          - local MT5 Python bridge (integrations/mt5/python_bridge)
    twelve_data  - Twelve Data REST API (default until MT5 bridge exists)

Run with the apps/api virtualenv (has httpx + asyncpg):

    cd apps/api
    .venv/Scripts/python ../../services/market-data/collectors/collector.py

Environment:
    COLLECT_PROVIDER     mt5 | twelve_data   (default twelve_data)
    MT5_BRIDGE_URL       default http://localhost:9000
    MT5_BRIDGE_TOKEN     bridge bearer token
    TWELVE_DATA_API_KEY  required for twelve_data provider
    DATABASE_URL         postgres(ql)://... (asyncpg accepts postgresql://)
    COLLECT_SYMBOLS      comma-separated, default EUR/USD,GBP/USD,USD/JPY,XAU/USD
    COLLECT_TIMEFRAMES   comma-separated, default M5,H1
    COLLECT_INTERVAL     seconds between cycles, default 300
    COLLECT_BACKFILL     bars per timeframe on first run, default 1000
"""

import asyncio
import os
import sys
from datetime import datetime, timezone

import asyncpg
import httpx

PROVIDER = os.environ.get("COLLECT_PROVIDER", "twelve_data")
BRIDGE_URL = os.environ.get("MT5_BRIDGE_URL", "http://localhost:9000").rstrip("/")
BRIDGE_TOKEN = os.environ.get("MT5_BRIDGE_TOKEN", "")
TD_API_KEY = os.environ.get("TWELVE_DATA_API_KEY", "")
DATABASE_URL = os.environ.get("DATABASE_URL", "")
SYMBOLS = [
    s.strip()
    for s in os.environ.get(
        "COLLECT_SYMBOLS", "EUR/USD,GBP/USD,USD/JPY,XAU/USD"
    ).split(",")
]
TIMEFRAMES = [
    t.strip()
    for t in os.environ.get("COLLECT_TIMEFRAMES", "M5,H1").split(",")
]
INTERVAL = int(os.environ.get("COLLECT_INTERVAL", "300"))
BACKFILL = int(os.environ.get("COLLECT_BACKFILL", "1000"))

TD_INTERVALS = {
    "M1": "1min", "M5": "5min", "M15": "15min", "M30": "30min",
    "H1": "1h", "H4": "4h", "D1": "1day",
}
TF_SECONDS = {
    "M1": 60, "M5": 300, "M15": 900, "M30": 1800,
    "H1": 3600, "H4": 14400, "D1": 86400,
}
SOURCE_NAME = "mt5-bridge" if PROVIDER == "mt5" else "twelve-data"

HEADERS = {"Authorization": f"Bearer {BRIDGE_TOKEN}"} if BRIDGE_TOKEN else {}

UPSERT_SQL = """
INSERT INTO market_candles
    (instrument_id, source_id, timeframe, open_time, open, high, low, close, tick_volume)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
ON CONFLICT (instrument_id, source_id, timeframe, open_time) DO NOTHING
"""


def validate_batch(candles: list[dict], timeframe: str) -> tuple[bool, list[str]]:
    issues = []
    tf_seconds = TF_SECONDS.get(timeframe.upper(), 300)
    candles = sorted(candles, key=lambda c: c["open_time"])
    if not candles:
        return False, ["empty batch"]
    last_open = candles[-1]["open_time"]
    if last_open.tzinfo is None:
        last_open = last_open.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - last_open).total_seconds()
    if age > 900 + tf_seconds * 4:
        issues.append(f"stale: latest candle {int(age)}s old")
    prev = None
    for i, c in enumerate(candles):
        o, h, lo, cl = c["open"], c["high"], c["low"], c["close"]
        if not (lo <= min(o, cl) and max(o, cl) <= h):
            issues.append(f"bad OHLC at {i}")
        if prev is not None:
            gap = (c["open_time"] - prev).total_seconds()
            # Market closures (weekend ~2d, holidays) legitimately gap;
            # only flag holes larger than 4 days.
            if gap > max(tf_seconds * 1.5, 4 * 86400):
                issues.append(f"gap at {i}: {int(gap/3600)}h")
        prev = c["open_time"]
    return (not issues, issues)


async def fetch_mt5(client: httpx.AsyncClient, symbol: str, tf: str, count: int) -> list[dict]:
    resp = await client.get(
        f"{BRIDGE_URL}/candles/{symbol.replace('/', '')}/{tf}",
        params={"n": count},
        headers=HEADERS,
    )
    resp.raise_for_status()
    return [
        {
            "open_time": datetime.fromtimestamp(c["time"], tz=timezone.utc),
            "open": c["open"], "high": c["high"],
            "low": c["low"], "close": c["close"],
            "tick_volume": c["tick_volume"],
        }
        for c in resp.json()["candles"]
    ]


async def fetch_twelve_data(client: httpx.AsyncClient, symbol: str, tf: str, count: int) -> list[dict]:
    interval = TD_INTERVALS.get(tf.upper())
    if interval is None:
        raise ValueError(f"Unsupported timeframe {tf}")
    resp = await client.get(
        "https://api.twelvedata.com/time_series",
        params={
            "symbol": symbol,
            "interval": interval,
            "outputsize": min(count, 5000),
            "timezone": "UTC",
            "apikey": TD_API_KEY,
        },
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("status") == "error":
        raise RuntimeError(f"Twelve Data: {data.get('message')}")
    return [
        {
            "open_time": datetime.fromisoformat(v["datetime"]).replace(tzinfo=timezone.utc),
            "open": float(v["open"]), "high": float(v["high"]),
            "low": float(v["low"]), "close": float(v["close"]),
            "tick_volume": int(float(v.get("volume") or 0)),
        }
        for v in reversed(data.get("values", []))
    ]


FETCHERS = {"mt5": fetch_mt5, "twelve_data": fetch_twelve_data}


async def resolve_ids(conn: asyncpg.Connection) -> dict:
    rows = await conn.fetch("SELECT id, symbol FROM instruments")
    src = await conn.fetchrow("SELECT id FROM data_sources WHERE name = $1", SOURCE_NAME)
    return {
        "instruments": {r["symbol"]: r["id"] for r in rows},
        "source_id": src["id"] if src else None,
    }


async def cycle(client: httpx.AsyncClient, conn: asyncpg.Connection, ids: dict) -> None:
    fetch = FETCHERS[PROVIDER]
    written = 0
    for symbol in SYMBOLS:
        inst_id = ids["instruments"].get(symbol)
        if inst_id is None or ids["source_id"] is None:
            print(f"[skip] unknown instrument/source for {symbol}")
            continue
        for tf in TIMEFRAMES:
            try:
                candles = await fetch(client, symbol, tf, BACKFILL)
            except Exception as e:
                print(f"[warn] {symbol} {tf}: {e}", flush=True)
                candles = None
            # Pace every attempt (success or failure) — TD free tier is 8 req/min
            # and quotes/websocket also consume credits. The MT5 bridge is
            # local, so it needs no pacing.
            if PROVIDER == "twelve_data":
                await asyncio.sleep(10)
            if candles is None:
                continue
            ok, issues = validate_batch(candles, tf)
            # A stale feed (weekend close, holiday, broker downtime) still
            # returns real historical candles — upserting them is safe
            # (idempotent, keyed by open_time). Only hard failures block.
            hard = [i for i in issues if not i.startswith("stale:")]
            if issues:
                print(f"[warn] {symbol} {tf} validation: {issues}")
            if hard:
                continue
            rows = [
                (inst_id, ids["source_id"], tf.upper(), c["open_time"],
                 c["open"], c["high"], c["low"], c["close"], c["tick_volume"])
                for c in candles
            ]
            await conn.executemany(UPSERT_SQL, rows)
            written += len(rows)
    print(f"[{datetime.now(timezone.utc).isoformat()}] provider={PROVIDER} upserted {written} candles")


async def main() -> None:
    if not DATABASE_URL:
        sys.exit("DATABASE_URL is not set")
    if PROVIDER == "twelve_data" and not TD_API_KEY:
        sys.exit("TWELVE_DATA_API_KEY is not set")
    dsn = DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(dsn)
    ids = await resolve_ids(conn)
    if ids["source_id"] is None:
        await conn.execute(
            "INSERT INTO data_sources (name, provider_type, configuration) VALUES ($1, 'external', '{}')",
            SOURCE_NAME,
        )
        ids = await resolve_ids(conn)
        print(f"registered data source '{SOURCE_NAME}'")
    async with httpx.AsyncClient(timeout=30) as client:
        while True:
            try:
                if conn.is_closed():
                    conn = await asyncpg.connect(dsn)
                await cycle(client, conn, ids)
            except Exception as e:
                print(f"[error] {e}", flush=True)
            await asyncio.sleep(INTERVAL)


if __name__ == "__main__":
    asyncio.run(main())
