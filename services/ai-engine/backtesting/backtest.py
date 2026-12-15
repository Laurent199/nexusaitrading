"""Backtest: replay historical candles through a trained model artifact and
simulate the exact trade logic the live system uses (ATR brackets, direction
thresholds, confidence filter), including spread cost and conservative
same-candle SL-first assumptions.

Usage (from repo root):
    cd apps/api
    .venv/Scripts/python ../../services/ai-engine/backtesting/backtest.py --symbol XAU/USD --timeframe M5
"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

import asyncpg
import joblib
import numpy as np
import pandas as pd

_REPO = Path(__file__).resolve().parents[3]
_env = _REPO / "apps" / "api" / ".env"
if _env.exists():
    for _line in _env.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # services/ai-engine

from features.builder import build_features  # noqa: E402
from indicators import atr  # noqa: E402

MODEL_DIR = Path(__file__).resolve().parents[3] / "models" / "artifacts"
BUY_THRESHOLD = 0.55
ATR_SL_MULT = 1.5
ATR_TP_MULT = 3.0
MAX_FORWARD = 60  # candles a trade may live before timeout close

# Rough per-symbol spread in price units (HFM-ish); cost is charged once per trade.
SPREADS = {"XAU/USD": 0.50, "XAG/USD": 0.03, "EUR/USD": 0.0002, "GBP/USD": 0.0003, "USD/JPY": 0.02}


async def load_all_candles(conn, symbol, timeframe):
    rows = await conn.fetch(
        """
        SELECT mc.open_time, mc.open, mc.high, mc.low, mc.close, mc.tick_volume
        FROM market_candles mc
        JOIN instruments i ON i.id = mc.instrument_id
        JOIN data_sources ds ON ds.id = mc.source_id
        WHERE i.symbol = $1 AND mc.timeframe = $2 AND ds.enabled = TRUE
        ORDER BY mc.open_time
        """,
        symbol, timeframe,
    )
    df = pd.DataFrame([dict(r) for r in rows])
    df["open_time"] = pd.to_datetime(df["open_time"], utc=True)
    for col in ("open", "high", "low", "close"):
        df[col] = df[col].astype(float)
    return df.drop_duplicates(subset="open_time").reset_index(drop=True)


def simulate_trades(df, feat, probas, horizon, spread, min_conf):
    """Replicate the live pipeline: direction from thresholds, then confidence filter."""
    close = df["close"].values
    high = df["high"].values
    low = df["low"].values
    times = df["open_time"].values
    atr_vals = atr(df["high"], df["low"], df["close"], 14).values

    trades = []
    idxs = feat.index.values
    open_until = -1  # one position at a time, like the live executor
    for row_i, p_up in zip(idxs, probas):
        if row_i <= open_until:
            continue
        p_down = 1.0 - p_up
        if p_up >= BUY_THRESHOLD:
            direction, conf = "BUY", p_up
        elif p_down >= BUY_THRESHOLD:
            direction, conf = "SELL", p_down
        else:
            continue
        if conf < min_conf:
            continue

        entry = close[row_i] + (spread / 2 if direction == "BUY" else -spread / 2)
        a = atr_vals[row_i]
        if not np.isfinite(a) or a <= 0:
            continue
        if direction == "BUY":
            sl, tp = entry - ATR_SL_MULT * a, entry + ATR_TP_MULT * a
        else:
            sl, tp = entry + ATR_SL_MULT * a, entry - ATR_TP_MULT * a

        outcome, exit_price, bars = "timeout", None, 0
        for j in range(row_i + 1, min(row_i + 1 + MAX_FORWARD, len(df))):
            bars = j - row_i
            hit_sl = low[j] <= sl if direction == "BUY" else high[j] >= sl
            hit_tp = high[j] >= tp if direction == "BUY" else low[j] <= tp
            if hit_sl:  # conservative: if both hit in one candle, assume SL first
                outcome, exit_price = "sl", sl
                break
            if hit_tp:
                outcome, exit_price = "tp", tp
                break
        if exit_price is None:
            last = min(row_i + MAX_FORWARD, len(df) - 1)
            exit_price, bars = close[last], last - row_i
            if bars <= 0:
                continue

        risk = abs(entry - sl)
        pnl_price = (exit_price - entry) if direction == "BUY" else (entry - exit_price)
        r_multiple = pnl_price / risk if risk > 0 else 0.0
        open_until = row_i + bars
        trades.append({
            "time": times[row_i], "direction": direction, "conf": conf,
            "outcome": outcome, "r": r_multiple, "bars": bars,
        })
    return trades


def summarize(trades, label):
    if not trades:
        print(f"  {label}: no trades")
        return
    rs = np.array([t["r"] for t in trades])
    wins = sum(1 for t in trades if t["r"] > 0)
    gross_w = sum(t["r"] for t in trades if t["r"] > 0)
    gross_l = abs(sum(t["r"] for t in trades if t["r"] < 0))
    pf = gross_w / gross_l if gross_l > 0 else float("inf")
    print(
        f"  {label}: {len(trades)} trades | winrate {wins/len(trades):.1%} | "
        f"avgR {rs.mean():+.3f} | total {rs.sum():+.1f}R | profit factor {pf:.2f}"
    )


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--timeframe", required=True)
    ap.add_argument("--since", default=None, help="only trade signals after this date (out-of-sample)")
    ap.add_argument("--artifact", default=None, help="use this artifact file directly instead of DB lookup")
    args = ap.parse_args()

    dsn = os.environ.get("DATABASE_URL", "").replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(dsn, statement_cache_size=0)

    rows = await conn.fetch(
        """
        SELECT DISTINCT ON (model_name) artifact_uri, metadata
        FROM ai_models WHERE status IN ('testing','active') AND artifact_uri IS NOT NULL
        ORDER BY model_name, created_at DESC
        """
    )
    chosen = None
    if args.artifact:
        art = joblib.load(args.artifact)
        chosen = (args.artifact, {"symbol": args.symbol, "timeframe": args.timeframe, "horizon": art.get("horizon", 1)})
    if not args.artifact:
        for r in rows:
            meta = r["metadata"]
            if isinstance(meta, str):
                meta = json.loads(meta)
            if meta.get("symbol") == args.symbol and meta.get("timeframe") == args.timeframe:
                chosen = (r["artifact_uri"], meta)
                break
    if not chosen:
        print(f"no model for {args.symbol} {args.timeframe}")
        return
    artifact = Path(chosen[0])
    if not artifact.is_absolute():
        artifact = MODEL_DIR / artifact.name
    bundle = joblib.load(artifact)
    model, features = bundle["model"], bundle["features"]
    horizon = int(chosen[1].get("horizon", 3))
    print(f"model: {artifact.name} horizon={horizon}")

    df = await load_all_candles(conn, args.symbol, args.timeframe)
    print(f"candles: {len(df)} from {df['open_time'].iloc[0]} to {df['open_time'].iloc[-1]}")

    feat = build_features(df, horizon=horizon)
    feat = feat.dropna(subset=features)
    X = feat[features]
    probas = model.predict_proba(X)[:, 1]  # batch = no lookahead, rows use only past data

    spread = SPREADS.get(args.symbol, 0.0003)
    since = pd.Timestamp(args.since, tz="utc") if args.since else None

    for min_conf in (0.55, 0.65, 0.75, 0.85):
        trades = simulate_trades(df, feat, probas, horizon, spread, min_conf)
        print(f"confidence >= {min_conf}:")
        summarize(trades, "all (in-sample incl.)")
        if since is not None:
            oos = [t for t in trades if pd.Timestamp(t["time"]).tz_localize("utc") >= since]
            summarize(oos, f"out-of-sample (after {args.since})")
    await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
