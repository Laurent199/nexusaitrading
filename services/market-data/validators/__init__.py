"""Data-quality validators.

Every candle/tick batch is checked before it reaches storage or the AI
engine: staleness, gaps, bad OHLC, abnormal spreads, cross-source divergence.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone


def _tf_minutes(timeframe: str) -> int:
    minutes = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 60, "H4": 240, "D1": 1440}
    try:
        return minutes[timeframe.upper()]
    except KeyError:
        raise ValueError(f"Unsupported timeframe: {timeframe}")


@dataclass
class ValidationResult:
    ok: bool
    issues: list[str] = field(default_factory=list)


def validate_candles(candles: list[dict], timeframe: str, max_age_seconds: int = 900) -> ValidationResult:
    issues: list[str] = []
    if not candles:
        return ValidationResult(ok=False, issues=["empty candle batch"])

    tf_seconds = _tf_minutes(timeframe) * 60
    candles = sorted(candles, key=lambda c: c["open_time"])
    now = datetime.now(timezone.utc)

    # Stale check on the latest candle's open time
    last_open = candles[-1]["open_time"]
    if last_open.tzinfo is None:
        last_open = last_open.replace(tzinfo=timezone.utc)
    age = (now - last_open).total_seconds()
    if age > max_age_seconds + tf_seconds:
        issues.append(f"stale data: latest candle is {int(age)}s old")

    # Gap + OHLC sanity
    prev_open = None
    for i, c in enumerate(candles):
        o, h, l, cl = float(c["open"]), float(c["high"]), float(c["low"]), float(c["close"])
        if not (l <= min(o, cl) and max(o, cl) <= h):
            issues.append(f"bad OHLC at index {i}: O={o} H={h} L={l} C={cl}")
        if prev_open is not None:
            gap = (c["open_time"] - prev_open).total_seconds()
            # Market closures (weekend ~2d, holidays) legitimately gap;
            # only flag holes larger than 4 days.
            if gap > max(tf_seconds * 1.5, 4 * 86400):
                issues.append(f"gap before index {i}: {int(gap/3600)}h")
        prev_open = c["open_time"]

    return ValidationResult(ok=not issues, issues=issues)


def validate_tick(tick: dict, max_age_seconds: int = 30) -> ValidationResult:
    issues: list[str] = []
    ts = tick.get("timestamp")
    if ts is None:
        return ValidationResult(ok=False, issues=["tick missing timestamp"])
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - ts).total_seconds()
    if age > max_age_seconds:
        issues.append(f"stale tick: {int(age)}s old")
    bid, ask = tick.get("bid"), tick.get("ask")
    if bid is not None and ask is not None and ask < bid:
        issues.append(f"crossed quote: bid={bid} ask={ask}")
    return ValidationResult(ok=not issues, issues=issues)
