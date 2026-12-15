"""Control experiment: identical triple-barrier training but with shuffled labels.
If this shows trading edge in the backtester, the pipeline leaks."""
import asyncio, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[0]))
import numpy as np
import pandas as pd
import joblib
import train_tb as tb
from features.builder import FEATURE_COLUMNS, build_features
from indicators import atr
import os

async def main():
    dsn = os.environ["DATABASE_URL"]
    df = await tb.load_candles(dsn, "XAU/USD", "M15")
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
    final = lgb.LGBMClassifier(n_estimators=400, learning_rate=0.03, num_leaves=15,
        min_child_samples=100, subsample=0.7, colsample_bytree=0.7, reg_lambda=5.0, verbose=-1)
    cutoff = pd.Timestamp("2026-09-01", tz="utc")
    times = pd.to_datetime(df["open_time"]).values
    mask = times[feat.index.values] < np.datetime64(cutoff.tz_convert(None).to_pydatetime())
    final.fit(X[mask], y[mask])
    art = Path(__file__).resolve().parents[3] / "models" / "artifacts" / "CONTROL_SHUFFLED.pkl"
    joblib.dump({"model": final, "features": FEATURE_COLUMNS, "horizon": 1}, art)
    print("control artifact saved")

if __name__ == "__main__":
    asyncio.run(main())
