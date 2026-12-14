"""Prediction evaluator (performance engine).

Scores stored predictions once their target_time has passed:
  - fetches the actual candle close at the target time
  - records actual_direction and directional_correct in prediction_results
  - marks the prediction status='evaluated'

Predictions are immutable once written — evaluation only appends results.

Usage (from repo root):
    cd apps/api
    set -a && . ./.env && set +a
    .venv/Scripts/python ../../services/performance/signal_evaluation/evaluate.py [--interval 300]
"""

import argparse
import asyncio
import os
import sys
from datetime import datetime, timezone

import asyncpg

PENDING_SQL = """
SELECT p.id, p.direction, p.entry_reference, p.target_time, p.timeframe,
       i.symbol
FROM predictions p
JOIN instruments i ON i.id = p.instrument_id
WHERE p.target_time <= NOW()
  AND p.status = 'active'
  AND p.direction IN ('BUY', 'SELL')
  AND NOT EXISTS (SELECT 1 FROM prediction_results r WHERE r.prediction_id = p.id)
ORDER BY p.target_time ASC
LIMIT 500
"""

# Candle whose open_time equals the prediction's target_time carries the
# outcome price in its close. Fall back to the nearest candle at/after.
CANDLE_SQL = """
SELECT close, open_time FROM market_candles mc
JOIN instruments i ON i.id = mc.instrument_id
WHERE i.symbol = $1 AND mc.timeframe = $2 AND mc.open_time >= $3
ORDER BY mc.open_time ASC
LIMIT 1
"""

RESULT_SQL = """
INSERT INTO prediction_results
    (prediction_id, actual_close, actual_direction, directional_correct, evaluated_at)
VALUES ($1, $2, $3, $4, $5)
ON CONFLICT (prediction_id) DO NOTHING
"""

MARK_SQL = "UPDATE predictions SET status = 'evaluated' WHERE id = $1"


async def evaluate(conn: asyncpg.Connection) -> int:
    pending = await conn.fetch(PENDING_SQL)
    scored = 0
    for p in pending:
        candle = await conn.fetchrow(CANDLE_SQL, p["symbol"], p["timeframe"], p["target_time"])
        if candle is None:
            continue  # market closed / missing data — retry next cycle
        actual_close = float(candle["close"])
        entry = float(p["entry_reference"]) if p["entry_reference"] is not None else None
        if entry is None:
            continue
        actual_dir = "BUY" if actual_close > entry else "SELL" if actual_close < entry else "FLAT"
        correct = (
            (p["direction"] == "BUY" and actual_dir == "BUY")
            or (p["direction"] == "SELL" and actual_dir == "SELL")
        )
        await conn.execute(
            RESULT_SQL, p["id"], actual_close, actual_dir, correct,
            datetime.now(timezone.utc),
        )
        await conn.execute(MARK_SQL, p["id"])
        scored += 1
    return scored


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=int, default=300)
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()

    dsn = os.environ.get("DATABASE_URL", "")
    if not dsn:
        sys.exit("DATABASE_URL is not set")
    conn = None

    while True:
        try:
            if conn is None or conn.is_closed():
                conn = await asyncpg.connect(dsn.replace("postgresql+asyncpg://", "postgresql://"))
            n = await evaluate(conn)
            if n:
                print(f"[{datetime.now(timezone.utc).isoformat()}] evaluated {n} predictions", flush=True)
        except Exception as e:
            print(f"[error] {e}", flush=True)
            if conn is not None and conn.is_closed():
                conn = None
        if args.once:
            break
        await asyncio.sleep(args.interval)
    if conn is not None and not conn.is_closed():
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
