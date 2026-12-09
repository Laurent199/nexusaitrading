"""Feature engineering: turn OHLC candles into a model-ready DataFrame.

Each row = one candle. The label is the direction of the NEXT candle
(or N candles ahead, per horizon). Features are computed only from data
available at that candle's close — no lookahead.
"""

import numpy as np
import pandas as pd

from indicators import atr, bollinger, ema, macd, rsi, returns, sma

FEATURE_COLUMNS = [
    "ret_1", "ret_3", "ret_12",
    "rsi_14", "rsi_7",
    "macd", "macd_signal", "macd_hist",
    "ema_9_gap", "ema_21_gap", "ema_50_gap",
    "atr_14_pct", "atr_14",
    "bb_width", "bb_pct_b",
    "volume_z",
    "hour_sin", "hour_cos",
]


def build_features(df: pd.DataFrame, horizon: int = 1) -> pd.DataFrame:
    """df needs columns: open_time, open, high, low, close, tick_volume."""
    df = df.sort_values("open_time").reset_index(drop=True).copy()
    close, high, low, vol = df["close"], df["high"], df["low"], df["tick_volume"].astype(float)

    out = pd.DataFrame(index=df.index)
    out["ret_1"] = returns(close, 1)
    out["ret_3"] = returns(close, 3)
    out["ret_12"] = returns(close, 12)
    out["rsi_14"] = rsi(close, 14)
    out["rsi_7"] = rsi(close, 7)
    m, s, h = macd(close)
    out["macd"], out["macd_signal"], out["macd_hist"] = m, s, h
    e9, e21, e50 = ema(close, 9), ema(close, 21), ema(close, 50)
    out["ema_9_gap"] = (close - e9) / close
    out["ema_21_gap"] = (close - e21) / close
    out["ema_50_gap"] = (close - e50) / close
    a = atr(high, low, close, 14)
    out["atr_14"] = a
    out["atr_14_pct"] = a / close
    mid, up, dn = bollinger(close, 20)
    out["bb_width"] = (up - dn) / mid
    out["bb_pct_b"] = (close - dn) / (up - dn).replace(0, float("nan"))
    vmean, vstd = vol.rolling(20).mean(), vol.rolling(20).std()
    out["volume_z"] = ((vol - vmean) / vstd.replace(0, float("nan"))).fillna(0.0)

    hour = pd.to_datetime(df["open_time"]).dt.hour
    angle = 2 * np.pi * hour / 24
    out["hour_sin"] = np.sin(angle)
    out["hour_cos"] = np.cos(angle)

    # Label: direction `horizon` candles ahead (1=up, 0=down, drop flats)
    future_close = close.shift(-horizon)
    label = (future_close > close).astype("float")
    label[(future_close == close)] = float("nan")
    out["label"] = label
    out["close"] = close
    out["open_time"] = df["open_time"]
    return out.replace([float("inf"), float("-inf")], float("nan")).dropna(subset=["label"] + FEATURE_COLUMNS[:8])
