"""Train a baseline direction model for one instrument/timeframe.

Walk-forward evaluation (time-ordered split, no shuffle), LightGBM +
XGBoost, accuracy report, artifact saved to models/artifacts/ and a row
registered in ai_models.

Usage (from repo root, apps/api venv):
    cd apps/api
    set -a && . ./.env && set +a
    .venv/Scripts/python ../../services/ai-engine/training/train.py \
        --symbol EUR/USD --timeframe M5 --horizon 3
"""

import argparse
import asyncio
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # services/ai-engine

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

ARTIFACT_DIR = Path(__file__).resolve().parents[3] / "models" / "artifacts"


async def load_candles(dsn: str, symbol: str, timeframe: str) -> pd.DataFrame:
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
    return df


def walk_forward_scores(model_fn, X: pd.DataFrame, y: pd.Series, n_splits: int = 5, gap: int = 3):
    """Time-ordered expanding-window CV. Returns (accuracies, aucs)."""
    n = len(X)
    fold = n // (n_splits + 1)
    accs, aucs = [], []
    for i in range(1, n_splits + 1):
        train_end = fold * i
        test_end = min(train_end + fold, n)
        if test_end <= train_end:
            break
        Xtr, ytr = X.iloc[:train_end - gap], y.iloc[:train_end - gap]
        Xte, yte = X.iloc[train_end:test_end], y.iloc[train_end:test_end]
        if ytr.nunique() < 2 or yte.nunique() < 2:
            continue
        model = model_fn()
        model.fit(Xtr, ytr)
        pred = model.predict(Xte)
        proba = model.predict_proba(Xte)[:, 1] if hasattr(model, "predict_proba") else pred
        accs.append(accuracy_score(yte, pred))
        try:
            aucs.append(roc_auc_score(yte, proba))
        except ValueError:
            pass
    return accs, aucs


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="EUR/USD")
    ap.add_argument("--timeframe", default="M5")
    ap.add_argument("--horizon", type=int, default=3, help="candles ahead for label")
    ap.add_argument("--model", choices=["lgbm", "xgb", "both"], default="both")
    ap.add_argument("--train-end", default=None, help="ISO date; final model uses only data before this (holdout stays pure)")
    args = ap.parse_args()

    dsn = os.environ.get("DATABASE_URL", "")
    if not dsn:
        sys.exit("DATABASE_URL is not set")

    print(f"loading candles for {args.symbol} {args.timeframe} ...")
    df = await load_candles(dsn, args.symbol, args.timeframe)
    print(f"{len(df)} candles loaded")
    if len(df) < 500:
        sys.exit("not enough candles — run the collector first")

    feat = build_features(df, horizon=args.horizon)
    feat = feat.dropna(subset=FEATURE_COLUMNS)
    X = feat[FEATURE_COLUMNS]
    y = feat["label"].astype(int)
    print(f"{len(feat)} samples, positive rate {y.mean():.3f}")

    models = {}
    if args.model in ("lgbm", "both"):
        import lightgbm as lgb
        models["lgbm"] = lambda: lgb.LGBMClassifier(
            n_estimators=300, learning_rate=0.05, num_leaves=31,
            subsample=0.8, colsample_bytree=0.8, verbose=-1,
        )
    if args.model in ("xgb", "both"):
        import xgboost as xgb
        models["xgb"] = lambda: xgb.XGBClassifier(
            n_estimators=300, learning_rate=0.05, max_depth=6,
            subsample=0.8, colsample_bytree=0.8, eval_metric="logloss",
        )

    results = {}
    for name, fn in models.items():
        accs, aucs = walk_forward_scores(fn, X, y)
        acc = float(np.mean(accs)) if accs else float("nan")
        auc = float(np.mean(aucs)) if aucs else float("nan")
        results[name] = {"accuracy": acc, "auc": auc, "folds": len(accs)}
        print(f"{name}: walk-forward accuracy={acc:.4f} auc={auc:.4f} ({len(accs)} folds)")

    # Train final model on pre-cutoff data only, so the holdout stays pure for backtesting
    best = min(results, key=lambda k: -results[k]["accuracy"])
    final = models[best]()
    if args.train_end:
        cutoff = pd.Timestamp(args.train_end, tz="utc")
        mask = pd.to_datetime(feat["open_time"]) < cutoff
        final.fit(X[mask], y[mask])
        print(f"final model trained on {mask.sum()} rows before {args.train_end} (holdout: {(~mask).sum()} rows)")
    else:
        final.fit(X, y)

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    artifact = ARTIFACT_DIR / f"{args.symbol.replace('/', '')}_{args.timeframe}_h{args.horizon}_{stamp}.pkl"
    joblib.dump(
        {"model": final, "features": FEATURE_COLUMNS, "symbol": args.symbol,
         "timeframe": args.timeframe, "horizon": args.horizon,
         "metrics": results[best], "trained_at": stamp},
        artifact,
    )
    print(f"saved artifact: {artifact}")

    # Register in ai_models
    conn = await asyncpg.connect(dsn.replace("postgresql+asyncpg://", "postgresql://"))
    try:
        import json
        await conn.execute(
            """
            INSERT INTO ai_models (model_name, version, artifact_uri, status, metadata)
            VALUES ($1, $2, $3, 'testing', $4::jsonb)
            """,
            f"{best}-{args.symbol.replace('/', '')}-{args.timeframe}",
            stamp,
            str(artifact),
            json.dumps({**results, "symbol": args.symbol, "timeframe": args.timeframe,
                        "horizon": args.horizon}),
        )
    finally:
        await conn.close()
    print("registered in ai_models (status=testing)")


if __name__ == "__main__":
    asyncio.run(main())
