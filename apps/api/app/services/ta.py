"""Technical indicators for the analysis endpoint.

Wraps services/ai-engine/indicators (pure pandas/numpy) so the API can
report the same indicator set the models train on.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

_AI_ENGINE = Path(__file__).resolve().parents[4] / "services" / "ai-engine"
if str(_AI_ENGINE) not in sys.path:
    sys.path.insert(0, str(_AI_ENGINE))

from indicators import atr, bollinger, ema, macd, rsi  # noqa: E402


def _f(v) -> float | None:
    try:
        f = float(v)
        return None if pd.isna(f) else round(f, 6)
    except (TypeError, ValueError):
        return None


def compute_indicators(candles: list) -> dict:
    """candles: CandleOut-like objects with open/high/low/close."""
    if len(candles) < 30:
        return {}
    df = pd.DataFrame(
        {
            "open": [float(c.open) for c in candles],
            "high": [float(c.high) for c in candles],
            "low": [float(c.low) for c in candles],
            "close": [float(c.close) for c in candles],
        }
    )
    close, high, low = df["close"], df["high"], df["low"]

    rsi_s = rsi(close, 14)
    macd_line, signal_line, hist = macd(close)
    atr_s = atr(high, low, close, 14)
    _, bb_up, bb_low = bollinger(close, 20)
    bb_mid = ema(close, 20)

    last_close = float(close.iloc[-1])
    bb_upper, bb_lower = float(bb_up.iloc[-1]), float(bb_low.iloc[-1])
    bb_range = bb_upper - bb_lower

    return {
        "close": round(last_close, 6),
        "rsi_14": _f(rsi_s.iloc[-1]),
        "macd": _f(macd_line.iloc[-1]),
        "macd_signal": _f(signal_line.iloc[-1]),
        "macd_hist": _f(hist.iloc[-1]),
        "atr_14": _f(atr_s.iloc[-1]),
        "ema_20": _f(ema(close, 20).iloc[-1]),
        "ema_50": _f(ema(close, 50).iloc[-1]),
        "bb_upper": round(bb_upper, 6),
        "bb_mid": _f(bb_mid.iloc[-1]),
        "bb_lower": round(bb_lower, 6),
        "bb_position": round((last_close - bb_lower) / bb_range, 4) if bb_range else None,
        "above_ema20": bool(last_close > float(ema(close, 20).iloc[-1])),
        "above_ema50": bool(last_close > float(ema(close, 50).iloc[-1])),
    }
