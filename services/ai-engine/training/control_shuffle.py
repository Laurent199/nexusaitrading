"""Control experiment: identical triple-barrier training but with shuffled labels.
If this shows trading edge in the backtester, the pipeline leaks or the market
drift — not the model — explains the profit.

Usage mirrors train_tb.py:
    .venv/Scripts/python ../../services/ai-engine/training/control_shuffle.py \
        --symbol XAU/USD --timeframe H1 --train-end 2026-09-01
"""
import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[0]))

import joblib
import numpy as np
import pandas as pd

import train_tb as tb
from features.builder import FEATURE_COLUMNS, build_features
from indicators import atr

_REPO = Path(__file__).resolve().parents[3]
_env = _REPO / "apps" / "api" / ".env"
if _env.exists():
    for _line in _env.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--timeframe", required=True)
    ap.add_argument("--train-end", required=True)
    args = ap.parse_args()

    dsn = os.environ["DATABASE_URL"]
    df = await tb.load_candles(dsn, args.symbol, args.timeframe)
    if df.empty:
        print(f"no candles for {args.symbol} {args.timeframe}")
        return
    atr_vals = atr(df["high"], df["low"], df["close"], 14).values
    feat = build_features(df, horizon=1).dropna(subset=FEATURE_COLUMNS)
    labels = tb.triple_barrier_labels(df, atr_vals)
    feat["tb_label"] = labels[feat.index.values]
    feat = feat.dropna(subset=["tb_label"])
    X = feat[FEATURE_COLUMNS]
    y = feat["tb_label"].astype(int).copy()
    rng = np.random.default_rng(42)
    y[:] = rng.permutation(y.values)  # destroy all real relationships

    import lightgbm as lgb
    final = lgb.LGBMClassifier(
        n_estimators=400, learning_rate=0.03, num_leaves=15,
        min_child_samples=100, subsample=0.7, colsample_bytree=0.7,
        reg_lambda=5.0, verbose=-1,
    )
    cutoff = pd.Timestamp(args.train_end, tz="utc")
    times = pd.to_datetime(df["open_time"]).values
    mask = times[feat.index.values] < np.datetime64(cutoff.tz_convert(None).to_pydatetime())
    final.fit(X[mask], y[mask])
    stamp = args.symbol.replace("/", "") + "_" + args.timeframe
    art = tb.ARTIFACT_DIR / f"CONTROL_SHUFFLED_{stamp}.pkl"
    art.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": final, "features": FEATURE_COLUMNS, "horizon": 1}, art)
    print(f"saved: {art}")


if __name__ == "__main__":
    asyncio.run(main())
