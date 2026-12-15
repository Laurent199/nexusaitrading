"""Backfill deep candle history from the local MT5 terminal into market_candles.

The collector only gathers data going forward; models need months/years of
history to train honestly. MT5 brokers keep deep history — page it in chunks
and upsert (idempotent via ON CONFLICT DO NOTHING).

Usage:
    cd apps/api
    .venv/Scripts/python ../../services/ai-engine/training/backfill.py [--months 12]
"""

import argparse
import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

_REPO = Path(__file__).resolve().parents[3]
_env = _REPO / "apps" / "api" / ".env"
if _env.exists():
    for _line in _env.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

import asyncpg  # noqa: E402
import MetaTrader5 as mt5  # noqa: E402

TF_MAP = {"M5": mt5.TIMEFRAME_M5, "M15": mt5.TIMEFRAME_M15, "H1": mt5.TIMEFRAME_H1}
SYMBOL_MAP = {
    "XAUUSD": "XAU/USD", "XAGUSD": "XAG/USD",
    "EURUSD": "EUR/USD", "GBPUSD": "GBP/USD", "USDJPY": "USD/JPY",
    "AUDUSD": "AUD/USD", "USDCAD": "USD/CAD", "USDCHF": "USD/CHF", "NZDUSD": "NZD/USD",
}
UPSERT = """
INSERT INTO market_candles
    (instrument_id, source_id, timeframe, open_time, open, high, low, close, tick_volume)
VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
ON CONFLICT (instrument_id, source_id, timeframe, open_time) DO NOTHING
"""
CHUNK = 50000  # rows per MT5 call


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", type=int, default=12)
    ap.add_argument("--timeframes", default="M5,M15,H1")
    ap.add_argument("--symbols", default="XAUUSD,EURUSD,GBPUSD,USDJPY")
    args = ap.parse_args()

    if not mt5.initialize():
        sys.exit(f"MT5 initialize failed: {mt5.last_error()}")

    dsn = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(dsn, statement_cache_size=0)

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=args.months * 30)

    for broker_sym in args.symbols.split(","):
        db_sym = SYMBOL_MAP.get(broker_sym.strip())
        if not db_sym:
            continue
        inst = await conn.fetchrow("SELECT id FROM instruments WHERE symbol=$1", db_sym)
        src = await conn.fetchrow("SELECT id FROM data_sources WHERE enabled=TRUE LIMIT 1")
        if not inst or not src:
            print(f"[skip] {db_sym}: no instrument/source row")
            continue
        mt5.symbol_select(broker_sym, True)
        for tf in args.timeframes.split(","):
            tf = tf.strip()
            total = 0
            # chunk in 80-day windows: larger single ranges fail with Invalid params
            cursor = start
            while cursor < end:
                chunk_end = min(cursor + timedelta(days=80), end)
                rates = mt5.copy_rates_range(broker_sym, TF_MAP[tf], cursor, chunk_end)
                cursor = chunk_end
                if rates is None or len(rates) == 0:
                    continue
                batch = []
                for r in rates:
                    batch.append((
                        inst["id"], src["id"], tf,
                        datetime.fromtimestamp(int(r["time"]), tz=timezone.utc),
                        float(r["open"]), float(r["high"]), float(r["low"]),
                        float(r["close"]), float(r["tick_volume"]),
                    ))
                    if len(batch) >= 5000:
                        await conn.executemany(UPSERT, batch)
                        total += len(batch)
                        batch = []
                if batch:
                    await conn.executemany(UPSERT, batch)
                    total += len(batch)
            print(f"[ok] {db_sym} {tf}: upserted up to {total} candles", flush=True)

    await conn.close()
    mt5.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
