"""Prediction generator.

For every registered AI model, loads the latest candles, computes features,
predicts direction probability and writes an immutable Prediction row.

Every prediction is stored BEFORE its target candle closes, so outcomes
can be verified later by the performance engine.

Usage (from repo root):
    cd apps/api
    set -a && . ./.env && set +a
    .venv/Scripts/python ../../services/ai-engine/inference/predictor.py [--once]
"""

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # services/ai-engine

import asyncpg
import joblib
import numpy as np
import pandas as pd

from features.builder import FEATURE_COLUMNS, build_features
from indicators import atr

TF_MINUTES = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 60, "H4": 240, "D1": 1440}
MODEL_DIR = Path(__file__).resolve().parents[3] / "models" / "artifacts"

BUY_THRESHOLD = 0.55
SELL_THRESHOLD = 0.45
ATR_SL_MULT = 1.5
ATR_TP_MULT = 3.0
CANDLE_LIMIT = 400


async def load_models(conn: asyncpg.Connection) -> list[dict]:
    rows = await conn.fetch(
        """
        SELECT DISTINCT ON (model_name)
               id, model_name, artifact_uri, metadata
        FROM ai_models
        WHERE status IN ('testing', 'active') AND artifact_uri IS NOT NULL
        ORDER BY model_name, created_at DESC
        """
    )
    return [dict(r) for r in rows]


async def load_candles(conn: asyncpg.Connection, symbol: str, timeframe: str) -> pd.DataFrame:
    rows = await conn.fetch(
        """
        SELECT mc.open_time, mc.open, mc.high, mc.low, mc.close, mc.tick_volume
        FROM market_candles mc
        JOIN instruments i ON i.id = mc.instrument_id
        JOIN data_sources ds ON ds.id = mc.source_id
        WHERE i.symbol = $1 AND mc.timeframe = $2 AND ds.enabled = TRUE
        ORDER BY mc.open_time DESC
        LIMIT $3
        """,
        symbol, timeframe, CANDLE_LIMIT,
    )
    df = pd.DataFrame([dict(r) for r in reversed(rows)])
    df["open_time"] = pd.to_datetime(df["open_time"], utc=True)
    for col in ("open", "high", "low", "close"):
        df[col] = df[col].astype(float)
    return df


async def instrument_id(conn: asyncpg.Connection, symbol: str):
    return await conn.fetchval("SELECT id FROM instruments WHERE symbol = $1", symbol)


async def predict_one(conn: asyncpg.Connection, model_row: dict) -> str | None:
    meta = model_row["metadata"]
    if isinstance(meta, str):
        meta = json.loads(meta)
    symbol, timeframe = meta["symbol"], meta["timeframe"]
    horizon = int(meta.get("horizon", 3))

    artifact = Path(model_row["artifact_uri"])
    if not artifact.is_absolute():
        artifact = MODEL_DIR / artifact.name
    if not artifact.exists():
        return f"[skip] {symbol} {timeframe}: artifact missing ({artifact})"
    bundle = joblib.load(artifact)
    model, features = bundle["model"], bundle["features"]

    df = await load_candles(conn, symbol, timeframe)
    if len(df) < 60:
        return f"[skip] {symbol} {timeframe}: only {len(df)} candles"

    feat = build_features(df, horizon=horizon)
    feat = feat.dropna(subset=features)
    if feat.empty:
        return f"[skip] {symbol} {timeframe}: no valid feature rows"

    last = feat.iloc[-1]
    X = feat[features].iloc[[-1]]
    proba = float(model.predict_proba(X)[0][1])
    p_up, p_down = proba, 1.0 - proba

    direction = (
        "BUY" if p_up >= BUY_THRESHOLD
        else "SELL" if p_down >= BUY_THRESHOLD
        else "WAIT"
    )

    close = float(df["close"].iloc[-1])
    a = float(atr(df["high"], df["low"], df["close"], 14).iloc[-1])
    if direction == "BUY":
        sl, tp = close - ATR_SL_MULT * a, close + ATR_TP_MULT * a
    elif direction == "SELL":
        sl, tp = close + ATR_SL_MULT * a, close - ATR_TP_MULT * a
    else:
        sl = tp = None

    last_open = df["open_time"].iloc[-1]
    target_time = last_open + timedelta(minutes=TF_MINUTES[timeframe.upper()] * horizon)

    # Idempotent: skip if a prediction for this model/target already exists
    exists = await conn.fetchval(
        """
        SELECT 1 FROM predictions
        WHERE model_id = $1 AND timeframe = $2 AND target_time = $3
        """,
        model_row["id"], timeframe, target_time,
    )
    if exists:
        return f"[skip] {symbol} {timeframe}: prediction already exists for {target_time}"

    inst_id = await instrument_id(conn, symbol)
    await conn.execute(
        """
        INSERT INTO predictions
            (instrument_id, model_id, timeframe, direction,
             probability_up, probability_down, entry_reference,
             target_price, stop_loss, take_profit,
             generated_at, target_time, status, features_snapshot)
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,'active',$13::jsonb)
        """,
        inst_id, model_row["id"], timeframe, direction,
        round(p_up, 6), round(p_down, 6), close,
        tp, sl, tp if direction != "WAIT" else None,
        datetime.now(timezone.utc), target_time,
        json.dumps({"model": bundle.get("metrics"), "last_close": close}),
    )
    return f"[ok] {symbol} {timeframe} {direction} p_up={p_up:.3f} entry={close:.5f} target={target_time}"


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="single pass then exit")
    ap.add_argument("--interval", type=int, default=60, help="seconds between passes")
    args = ap.parse_args()

    dsn = os.environ.get("DATABASE_URL", "")
    if not dsn:
        sys.exit("DATABASE_URL is not set")
    conn = None

    while True:
        try:
            if conn is None or conn.is_closed():
                conn = await asyncpg.connect(dsn.replace("postgresql+asyncpg://", "postgresql://"))
            models = await load_models(conn)
            if not models:
                print("[info] no trained models registered yet — run training/train.py first")
            for m in models:
                try:
                    print(await predict_one(conn, m), flush=True)
                except Exception as e:
                    print(f"[error] {m['model_name']}: {e}", flush=True)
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
