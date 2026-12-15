"""Triple-barrier training: predict whether a BUY's take-profit hits before its
stop-loss, using the exact ATR bracket geometry the executor trades with.

This aligns the model objective with how trades actually make money, unlike
direction-N-candles-ahead labels. Honest methodology:
  - embargoed walk-forward CV for model selection
  - final model trains ONLY on data before --train-end; the holdout is
    evaluated by the trade-level backtester, never touched in training

Usage:
    cd apps/api
    .venv/Scripts/python ../../services/ai-engine/training/train_tb.py \
        --symbol XAU/USD --timeframe H1 --train-end 2026-09-01
"""

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_REPO = Path(__file__).resolve().parents[3]
_env = _REPO / "apps" / "api" / ".env"
if _env.exists():
    for _line in _env.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

import asyncpg
import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, roc_auc_score

from features.builder import FEATURE_COLUMNS, build_features
from indicators import atr

ARTIFACT_DIR = Path(__file__).resolve().parents[3] / "models" / "artifacts"
ATR_SL_MULT = 1.5
ATR_TP_MULT = 3.0
MAX_FORWARD = 48  # candles a barrier scan may run (H1: 2 trading days)


async def load_candles(dsn, symbol, timeframe):
    conn = await asyncpg.connect(dsn.replace("postgresql+asyncpg://", "postgresql://"))
    try:
        rows = await conn.fetch(
            """
            SELECT mc.open_time, mc.open, mc.high, mc.low, mc.close, mc.tick_volume
            FROM market_candles mc
            JOIN instruments i ON i.id = mc.instrument_id
            JOIN data_sources ds ON ds.id = mc.source_id
            WHERE i.symbol = $1 AND mc.timeframe = $2 AND ds.name = 'mt5-bridge'
            ORDER BY mc.open_time ASC
            """,
            symbol, timeframe,
        )
    finally:
        await conn.close()
    df = pd.DataFrame([dict(r) for r in rows])
    df["open_time"] = pd.to_datetime(df["open_time"], utc=True)
    for col in ("open", "high", "low", "close"):
        df[col] = df[col].astype(float)
    return df.drop_duplicates(subset="open_time").reset_index(drop=True)


def triple_barrier_labels(df, atr_vals):
    """1 if a BUY entered at this candle's close hits TP before SL; 0 if SL first.
    NaN when neither barrier is hit within MAX_FORWARD candles."""
    close = df["close"].values
    high = df["high"].values
    low = df["low"].values
    n = len(df)
    labels = np.full(n, np.nan)
    for i in range(n - 1):
        a = atr_vals[i]
        if not np.isfinite(a) or a <= 0:
            continue
        entry = close[i]
        tp, sl = entry + ATR_TP_MULT * a, entry - ATR_SL_MULT * a
        end = min(i + 1 + MAX_FORWARD, n)
        for j in range(i + 1, end):
            hit_sl = low[j] <= sl
            hit_tp = high[j] >= tp
            if hit_sl:
                labels[i] = 0.0
                break
            if hit_tp:
                labels[i] = 1.0
                break
    return labels


def walk_forward_scores(model_fn, X, y, n_splits=5, gap=10):
    n = len(X)
    fold = n // (n_splits + 1)
    accs, aucs = [], []
    for i in range(1, n_splits + 1):
        train_end = fold * i
        test_end = min(train_end + fold, n)
        if test_end - train_end < 50 or train_end - gap < 200:
            continue
        Xtr, ytr = X.iloc[:train_end - gap], y.iloc[:train_end - gap]
        Xte, yte = X.iloc[train_end:test_end], y.iloc[train_end:test_end]
        if ytr.nunique() < 2 or yte.nunique() < 2:
            continue
        m = model_fn()
        m.fit(Xtr, ytr)
        proba = m.predict_proba(Xte)[:, 1]
        accs.append(accuracy_score(yte, m.predict(Xte)))
        aucs.append(roc_auc_score(yte, proba))
    return accs, aucs


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--timeframe", required=True)
    ap.add_argument("--train-end", required=True)
    ap.add_argument("--model", choices=["lgbm", "xgb"], default="lgbm")
    args = ap.parse_args()

    dsn = os.environ["DATABASE_URL"]
    print(f"loading {args.symbol} {args.timeframe} ...")
    df = await load_candles(dsn, args.symbol, args.timeframe)
    print(f"{len(df)} candles")

    atr_vals = atr(df["high"], df["low"], df["close"], 14).values
    feat = build_features(df, horizon=1)  # features only; labels overridden below
    feat = feat.dropna(subset=FEATURE_COLUMNS)
    labels = triple_barrier_labels(df, atr_vals)
    feat["tb_label"] = labels[feat.index.values]
    feat = feat.dropna(subset=["tb_label"])
    X = feat[FEATURE_COLUMNS]
    y = feat["tb_label"].astype(int)
    print(f"{len(feat)} labeled samples, BUY-win rate {y.mean():.3f}")

    import lightgbm as lgb
    import xgboost as xgb
    factories = {
        "lgbm": lambda: lgb.LGBMClassifier(
            n_estimators=400, learning_rate=0.03, num_leaves=15, min_child_samples=100,
            subsample=0.7, colsample_bytree=0.7, reg_lambda=5.0, verbose=-1),
        "xgb": lambda: xgb.XGBClassifier(
            n_estimators=400, learning_rate=0.03, max_depth=4, min_child_weight=50,
            subsample=0.7, colsample_bytree=0.7, reg_lambda=5.0, eval_metric="logloss"),
    }

    results = {}
    for name in (["lgbm", "xgb"] if args.model == "lgbm" else [args.model]):
        accs, aucs = walk_forward_scores(factories[name], X, y)
        if accs:
            results[name] = {"accuracy": float(np.mean(accs)), "auc": float(np.mean(aucs)), "folds": len(accs)}
            print(f"{name}: embargoed walk-forward acc={results[name]['accuracy']:.4f} auc={results[name]['auc']:.4f}")

    best = max(results, key=lambda k: results[k]["auc"])
    final = factories[best]()
    cutoff = pd.Timestamp(args.train_end, tz="utc")
    times = pd.to_datetime(df["open_time"]).values
    mask = times[feat.index.values] < np.datetime64(cutoff.tz_convert(None).to_pydatetime())
    final.fit(X[mask], y[mask])
    print(f"final model trained on {int(mask.sum())} rows before {args.train_end}; holdout {int((~mask).sum())} rows")

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    artifact = ARTIFACT_DIR / f"TB_{args.symbol.replace('/', '')}_{args.timeframe}_{stamp}.pkl"
    joblib.dump(
        {"model": final, "features": FEATURE_COLUMNS, "symbol": args.symbol,
         "timeframe": args.timeframe, "horizon": 1, "label": "triple_barrier",
         "metrics": results[best], "trained_at": stamp, "train_end": args.train_end},
        artifact,
    )
    print(f"saved: {artifact}")

    conn = await asyncpg.connect(dsn.replace("postgresql+asyncpg://", "postgresql://"))
    try:
        await conn.execute(
            """
            INSERT INTO ai_models (model_name, version, artifact_uri, status, metadata)
            VALUES ($1, $2, $3, 'testing', $4::jsonb)
            """,
            f"tb-{best}-{args.symbol.replace('/', '')}-{args.timeframe}",
            stamp, str(artifact),
            json.dumps({**results, "symbol": args.symbol, "timeframe": args.timeframe,
                        "horizon": 1, "label": "triple_barrier", "train_end": args.train_end}),
        )
    finally:
        await conn.close()
    print("registered (status=testing)")


if __name__ == "__main__":
    asyncio.run(main())
