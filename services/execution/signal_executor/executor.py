"""Signal executor — converts qualifying predictions into broker orders.

Polls active BUY/SELL predictions, applies the same gates as the API
(TRADING_ENABLED, EXECUTION_MODE=automatic, per-account enabled flag),
sizes volume from max_risk_percent + broker symbol specs, dispatches
through the execution gateway, and records orders/trades idempotently
(orders.prediction_id dedupe).

Run from apps/api so .env resolves:
    cd apps/api && set -a && . ./.env && set +a
    .venv/Scripts/python ../../services/execution/signal_executor/executor.py

Env:
    EXECUTOR_ENABLED        master switch for this loop (default false)
    EXECUTOR_ACCOUNT_IDS     optional comma-separated account UUID allowlist
    EXECUTOR_USE_GLOBAL_MT5_BRIDGE use server MT5_BRIDGE_URL/TOKEN without decrypting per-account credentials
    EXECUTOR_INTERVAL       seconds between scans (default 1)
    EXECUTOR_MIN_CONFIDENCE minimum directional model probability (default 0.75)
    EXECUTOR_ADVERSE_EXIT_CONFIDENCE probability to close on a fresh reversal (default 0.80)
    EXECUTOR_MODEL_STATUSES comma-separated ai_models.status allowed
                            (default "active" — conservative)
    EXECUTOR_MAX_AGE_MIN    ignore predictions older than this (default 15)
    EXECUTOR_LOSS_COOLDOWN_MIN  pause this many minutes after N consecutive
                            losses before auto-resuming (default 60)
    EXECUTOR_CATEGORIES     comma-separated instrument categories to trade (default "forex")
    EXECUTOR_RISK_FLOOR     fraction of max risk used when accuracy is unproven (default 0.25)
    EXECUTOR_RISK_FULL_EDGE accuracy lower bound above 50% that earns full risk (default 0.10)
    EXECUTOR_LIVE_MAX_RISK_PERCENT hard per-trade risk cap on live accounts (default 0.5)
    EXECUTOR_MAX_SPREAD_SL_RATIO skip when spread exceeds this share of the stop distance (default 0.15)
    EXECUTOR_NEWS_BLACKOUT  skip entries around scheduled news (default true)
    EXECUTOR_NEWS_BEFORE_MIN / EXECUTOR_NEWS_AFTER_MIN blackout window (default 30 / 30)
    EXECUTOR_NEWS_IMPACTS   comma-separated impact levels that trigger it (default "high")
    EXECUTOR_NEWS_FAIL_CLOSED skip entries when the calendar is unavailable (default true)
    EXECUTOR_NEWS_URL       calendar feed URL
    EXECUTOR_SCALP_MODE     override prediction TP/SL with tight brackets (default false)
    EXECUTOR_SCALP_TP_PIPS / EXECUTOR_SCALP_SL_PIPS  forex bracket distances (default 10/10)
    EXECUTOR_SCALP_TP_PCT / EXECUTOR_SCALP_SL_PCT    non-forex bracket distances in % (default 0.1)
"""

import asyncio
import math
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import asyncpg

_REPO = Path(__file__).resolve().parents[3]
for p in (_REPO / "services", _REPO / "apps" / "api"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

# Load apps/api/.env (same pattern as the bridge)
_env = _REPO / "apps" / "api" / ".env"
if _env.exists():
    for _line in _env.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

from app.security.broker_credentials import decrypt_credentials  # noqa: E402
from execution.bridge_service import bridge_service  # noqa: E402
from execution import alerter  # noqa: E402
from execution.gateway.gateway import dispatch_close, dispatch_market_order  # noqa: E402
from execution.signal_executor import news  # noqa: E402

ENABLED = os.environ.get("EXECUTOR_ENABLED", "false").lower() == "true"
USE_GLOBAL_MT5_BRIDGE = os.environ.get("EXECUTOR_USE_GLOBAL_MT5_BRIDGE", "false").lower() == "true"
SHADOW = os.environ.get("EXECUTOR_SHADOW", "false").lower() == "true"
SHADOW_TIMEOUT_HOURS = float(os.environ.get("EXECUTOR_SHADOW_TIMEOUT_HOURS", "24"))
ACCOUNT_ALLOWLIST = tuple(
    uuid.UUID(value.strip())
    for value in os.environ.get("EXECUTOR_ACCOUNT_IDS", "").split(",")
    if value.strip()
)
INTERVAL = max(1, int(os.environ.get("EXECUTOR_INTERVAL", "1")))
MODEL_STATUSES = tuple(
    s.strip() for s in os.environ.get("EXECUTOR_MODEL_STATUSES", "active").split(",") if s.strip()
)
MAX_AGE_MIN = int(os.environ.get("EXECUTOR_MAX_AGE_MIN", "15"))
MAX_VOLUME = float(os.environ.get("EXECUTOR_MAX_VOLUME", "0.5"))
MIN_CONFIDENCE = float(os.environ.get("EXECUTOR_MIN_CONFIDENCE", "0.75"))
MAX_CONFIDENCE = float(os.environ.get("EXECUTOR_MAX_CONFIDENCE", "1.0"))
ADVERSE_EXIT_CONFIDENCE = float(os.environ.get("EXECUTOR_ADVERSE_EXIT_CONFIDENCE", "0.80"))
TREND_FILTER = os.environ.get("EXECUTOR_TREND_FILTER", "true").lower() == "true"
# Require N distinct models to agree on the same symbol/tf/direction
MIN_MODELS = int(os.environ.get("EXECUTOR_MIN_MODELS", "1"))
# Auto pair selection: only trade symbol+timeframe buckets whose live
# evaluated directional accuracy clears these bars.
MIN_ACCURACY = float(os.environ.get("EXECUTOR_MIN_ACCURACY", "0.55"))
MIN_SAMPLES = int(os.environ.get("EXECUTOR_MIN_SAMPLES", "10"))
# Pause an account after N consecutive losing trades; auto-resumes after
# EXECUTOR_LOSS_COOLDOWN_MIN minutes measured from the latest loss.
MAX_CONSEC_LOSSES = int(os.environ.get("EXECUTOR_MAX_CONSEC_LOSSES", "3"))
LOSS_COOLDOWN_MIN = int(os.environ.get("EXECUTOR_LOSS_COOLDOWN_MIN", "60"))
CATEGORIES = tuple(
    s.strip() for s in os.environ.get("EXECUTOR_CATEGORIES", "forex,metal,crypto").split(",") if s.strip()
)
# Risk scales from RISK_FLOOR x max risk (unproven) to full max risk once the
# accuracy lower bound reaches 50% + RISK_FULL_EDGE.
RISK_FLOOR = float(os.environ.get("EXECUTOR_RISK_FLOOR", "0.25"))
RISK_FULL_EDGE = float(os.environ.get("EXECUTOR_RISK_FULL_EDGE", "0.10"))
LIVE_MAX_RISK_PERCENT = float(os.environ.get("EXECUTOR_LIVE_MAX_RISK_PERCENT", "0.5"))
MAX_SPREAD_SL_RATIO = float(os.environ.get("EXECUTOR_MAX_SPREAD_SL_RATIO", "0.15"))
# Scalping mode: replace the prediction's TP/SL with tight fixed brackets
# around the live entry. Forex distances are in pips; other categories use
# percentage of price (pip conventions differ too much across metals/indices/
# crypto for a single pip size to be meaningful).
SCALP_MODE = os.environ.get("EXECUTOR_SCALP_MODE", "false").lower() == "true"
SCALP_TP_PIPS = float(os.environ.get("EXECUTOR_SCALP_TP_PIPS", "10"))
SCALP_SL_PIPS = float(os.environ.get("EXECUTOR_SCALP_SL_PIPS", "10"))
SCALP_TP_PCT = float(os.environ.get("EXECUTOR_SCALP_TP_PCT", "0.1"))
SCALP_SL_PCT = float(os.environ.get("EXECUTOR_SCALP_SL_PCT", "0.1"))

NEWS_BLACKOUT = os.environ.get("EXECUTOR_NEWS_BLACKOUT", "true").lower() == "true"
NEWS_BEFORE_MIN = int(os.environ.get("EXECUTOR_NEWS_BEFORE_MIN", "30"))
NEWS_AFTER_MIN = int(os.environ.get("EXECUTOR_NEWS_AFTER_MIN", "30"))
NEWS_IMPACTS = {
    s.strip().lower() for s in os.environ.get("EXECUTOR_NEWS_IMPACTS", "high").split(",") if s.strip()
}
NEWS_FAIL_CLOSED = os.environ.get("EXECUTOR_NEWS_FAIL_CLOSED", "true").lower() == "true"
NEWS_URL = os.environ.get(
    "EXECUTOR_NEWS_URL", "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
)


def _dsn() -> str:
    return os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")


def _env_bool(name: str) -> bool:
    return os.environ.get(name, "false").lower() == "true"


async def enabled_accounts(conn: asyncpg.Connection) -> list[dict]:
    """Accounts opted into automation, joined with their risk settings."""
    query = """
        SELECT ta.id AS account_id, ta.user_id, ta.platform,
               ta.environment, ta.broker_credentials_encrypted,
               ta.account_reference,
               es.max_risk_percent,
               es.max_daily_loss_percent, es.max_open_positions
        FROM execution_settings es
        JOIN trading_accounts ta ON ta.id = es.account_id
        LEFT JOIN user_subscriptions us ON us.user_id = ta.user_id
        LEFT JOIN subscription_plans sp ON sp.slug = us.plan_slug
        WHERE es.enabled = TRUE
          AND es.require_confirmation = FALSE
          AND (
              ta.environment <> 'live'
              OR (us.status = 'active' AND (
                  (sp.live_execution AND (us.expires_at IS NULL OR us.expires_at > NOW()))
                  OR COALESCE(us.usage_credits, 0) > 0
              ))
          )
    """
    if ACCOUNT_ALLOWLIST:
        query += " AND ta.id = ANY($1::uuid[])"
        rows = await conn.fetch(query, list(ACCOUNT_ALLOWLIST))
    else:
        rows = await conn.fetch(query)
    return [
        dict(r)
        for r in rows
    ]


async def open_positions_by_account(accounts: list[dict]) -> dict[str, list[dict]]:
    result: dict[str, list[dict]] = {}
    for account in accounts:
        account_id = str(account["account_id"])
        adapter = account["_adapter"]
        result[account_id] = await adapter.get_positions(account_id)
    return result


async def candidate_predictions(conn: asyncpg.Connection) -> list[dict]:
    rows = await conn.fetch(
        """
          SELECT p.id, p.direction, p.entry_reference, p.stop_loss,
               p.take_profit, p.probability_up, p.probability_down,
               p.timeframe, p.generated_at, i.symbol, i.category, m.status AS model_status
        FROM predictions p
        JOIN instruments i ON i.id = p.instrument_id
        LEFT JOIN ai_models m ON m.id = p.model_id
        WHERE p.status = 'active'
          AND p.direction IN ('BUY', 'SELL')
          AND p.stop_loss IS NOT NULL
          AND p.take_profit IS NOT NULL
          AND p.target_time > NOW()
          AND i.category = ANY($3::text[])
          AND i.enabled = TRUE
          AND p.generated_at > NOW() - make_interval(mins => $1)
          AND (m.id IS NULL OR m.status = ANY($2::text[]))
          AND NOT EXISTS (
              SELECT 1 FROM orders o WHERE o.prediction_id = p.id
          )
        ORDER BY p.generated_at DESC
        """,
        MAX_AGE_MIN,
        list(MODEL_STATUSES),
        list(CATEGORIES),
    )
    return [dict(r) for r in rows]


def directional_probability(prediction: dict) -> float:
    """Return the model probability for the prediction's chosen direction."""
    key = "probability_up" if prediction.get("direction") == "BUY" else "probability_down"
    value = prediction.get(key)
    try:
        probability = float(value)
    except (TypeError, ValueError):
        return 0.0
    return probability if 0.0 <= probability <= 1.0 else 0.0


def valid_bracket(prediction: dict) -> bool:
    """Require entry, stop, and target to bracket the market in trade direction."""
    try:
        entry = float(prediction["entry_reference"])
        stop = float(prediction["stop_loss"])
        target = float(prediction["take_profit"])
    except (KeyError, TypeError, ValueError):
        return False
    if prediction.get("direction") == "BUY":
        return stop < entry < target
    if prediction.get("direction") == "SELL":
        return target < entry < stop
    return False


def account_trading_gate(platform: str, account_info: dict | None) -> str | None:
    """Return a fail-closed reason when account equity or MT5 permission is absent."""
    if not account_info:
        return "broker account data unavailable"
    try:
        equity = float(account_info.get("equity") or 0.0)
    except (TypeError, ValueError):
        return "broker equity unavailable"
    if equity <= 0:
        return "broker equity unavailable"
    if platform == "mt5":
        if account_info.get("trade_allowed") is not True:
            return "MT5 account trading not allowed"
        if account_info.get("terminal_trade_allowed") is not True:
            return "MT5 terminal Algo Trading disabled or unavailable"
        if account_info.get("terminal_tradeapi_disabled") is True:
            return "MT5 terminal API trading disabled"
    return None


def login_mismatch(account: dict, account_info: dict | None) -> str | None:
    """Fail closed when the terminal is logged into a different account than registered."""
    expected = str(account.get("account_reference") or "").strip()
    actual = str((account_info or {}).get("login") or "").strip()
    if expected and actual and expected != actual:
        return f"terminal is logged into account {actual}, not {expected}"
    return None


def rank_predictions(predictions: list[dict]) -> list[dict]:
    """Filter invalid/under-threshold signals, then rank by directional score."""
    eligible = [
        prediction
        for prediction in predictions
        if MIN_CONFIDENCE <= directional_probability(prediction) <= MAX_CONFIDENCE
        and valid_bracket(prediction)
    ]
    return sorted(eligible, key=directional_probability, reverse=True)


def adverse_signal_for_position(
    position: dict,
    opened_at: datetime,
    predictions: list[dict],
) -> dict | None:
    """Find a fresh, high-confidence prediction against an open position."""
    position_side = str(position.get("type", "")).upper()
    if position_side not in {"BUY", "SELL"}:
        return None
    symbol = str(position.get("symbol", "")).upper().replace("/", "")
    if opened_at.tzinfo is None:
        opened_at = opened_at.replace(tzinfo=timezone.utc)
    adverse_side = "SELL" if position_side == "BUY" else "BUY"
    candidates = []
    for prediction in predictions:
        signal_time = prediction.get("generated_at")
        if not isinstance(signal_time, datetime):
            continue
        if signal_time.tzinfo is None:
            signal_time = signal_time.replace(tzinfo=timezone.utc)
        if (
            str(prediction.get("direction", "")).upper() != adverse_side
            or str(prediction.get("symbol", "")).upper().replace("/", "") != symbol
            or signal_time <= opened_at
        ):
            continue
        if directional_probability(prediction) >= ADVERSE_EXIT_CONFIDENCE:
            candidates.append(prediction)
    return max(candidates, key=directional_probability, default=None)


async def trend_allows(conn: asyncpg.Connection, symbol: str, timeframe: str, side: str) -> bool:
    """EMA-50 trend gate: BUY only above, SELL only below."""
    import pandas as pd

    rows = await conn.fetch(
        """
        SELECT mc.close
        FROM market_candles mc
        JOIN instruments i ON i.id = mc.instrument_id
        WHERE i.symbol = $1 AND mc.timeframe = $2
        ORDER BY mc.open_time DESC LIMIT 60
        """,
        symbol, timeframe,
    )
    if len(rows) < 50:
        return True  # not enough data — don't block
    closes = pd.Series([float(r["close"]) for r in reversed(rows)])
    ema50 = float(closes.ewm(span=50, adjust=False).mean().iloc[-1])
    last = float(closes.iloc[-1])
    return last > ema50 if side == "BUY" else last < ema50


async def symbol_scores(conn: asyncpg.Connection) -> dict:
    """Live directional accuracy per (symbol, timeframe) from evaluated predictions."""
    rows = await conn.fetch(
        """
        SELECT i.symbol, p.timeframe,
               COUNT(*) AS n,
               AVG(CASE WHEN pr.directional_correct THEN 1.0 ELSE 0.0 END) AS acc
        FROM prediction_results pr
        JOIN predictions p ON p.id = pr.prediction_id
        JOIN instruments i ON i.id = p.instrument_id
        WHERE pr.directional_correct IS NOT NULL
        GROUP BY i.symbol, p.timeframe
        """
    )
    return {(r["symbol"], r["timeframe"]): (int(r["n"]), float(r["acc"])) for r in rows}


async def band_scores(conn: asyncpg.Connection) -> dict:
    """Live directional accuracy per 5-point confidence band, across all symbols."""
    rows = await conn.fetch(
        """
        SELECT FLOOR(GREATEST(p.probability_up, p.probability_down) * 20 + 0.000001)::int AS band,
               COUNT(*) AS n,
               AVG(CASE WHEN pr.directional_correct THEN 1.0 ELSE 0.0 END) AS acc
        FROM prediction_results pr
        JOIN predictions p ON p.id = pr.prediction_id
        WHERE pr.directional_correct IS NOT NULL
          AND p.direction IN ('BUY', 'SELL')
          AND p.probability_up IS NOT NULL AND p.probability_down IS NOT NULL
        GROUP BY 1
        """
    )
    return {int(r["band"]): (int(r["n"]), float(r["acc"])) for r in rows}


def confidence_band(probability: float) -> int:
    return int(probability * 20 + 0.000001)


def wilson_lower(n: int, acc: float, z: float = 1.0) -> float:
    """Lower confidence bound on accuracy, so small samples earn little trust."""
    if n <= 0:
        return 0.0
    denom = 1 + z * z / n
    centre = acc + z * z / (2 * n)
    margin = z * math.sqrt(acc * (1 - acc) / n + z * z / (4 * n * n))
    return (centre - margin) / denom


def effective_max_risk(max_risk_percent: float, environment: str | None) -> float:
    """The account's max risk per trade, hard-capped on live accounts."""
    if environment == "live":
        return min(max_risk_percent, LIVE_MAX_RISK_PERCENT)
    return max_risk_percent


def scaled_risk_percent(
    max_risk_percent: float, bucket: tuple[int, float], band: tuple[int, float]
) -> float:
    """Risk per trade scaled by measured accuracy of the pair and of the confidence band."""
    lower = min(wilson_lower(*bucket), wilson_lower(*band))
    edge = min(1.0, max(0.0, (lower - 0.5) / RISK_FULL_EDGE)) if RISK_FULL_EDGE > 0 else 0.0
    return max_risk_percent * (RISK_FLOOR + (1.0 - RISK_FLOOR) * edge)


def scalp_distances(category: str, entry: float, symbol: str = "") -> tuple[float, float]:
    """(tp_distance, sl_distance) for scalping mode. Forex in pips assuming a
    5/3-digit broker (pip = 0.0001, or 0.01 for JPY pairs); other categories in
    percent of price."""
    cat = (category or "").lower()
    if cat == "forex":
        pip = 0.01 if "JPY" in symbol.upper() else 0.0001
        return SCALP_TP_PIPS * pip, SCALP_SL_PIPS * pip
    return entry * SCALP_TP_PCT / 100.0, entry * SCALP_SL_PCT / 100.0


def scalp_brackets(direction: str, entry: float, category: str, symbol: str = "") -> tuple[float, float]:
    """Tight TP/SL bracketed around the actual entry for scalping mode."""
    tp_dist, sl_dist = scalp_distances(category, entry, symbol)
    if direction == "BUY":
        return entry - sl_dist, entry + tp_dist
    return entry + sl_dist, entry - tp_dist


def live_entry_gate(
    direction: str, stop: float, target: float, quote: dict | None
) -> tuple[float | None, str | None]:
    """Check the live quote against the bracket and spread. Returns (entry, skip reason)."""
    try:
        bid, ask = float(quote["bid"]), float(quote["ask"])
    except (KeyError, TypeError, ValueError):
        return None, None
    if bid <= 0 or ask < bid:
        return None, None
    if direction == "BUY":
        entry, inside = ask, stop < bid and ask < target
    else:
        entry, inside = bid, target < bid and ask < stop
    if not inside:
        return None, "price has moved outside the stop-loss/take-profit bracket"
    if ask - bid > MAX_SPREAD_SL_RATIO * abs(entry - stop):
        return None, f"spread {ask - bid:.5f} too wide for stop distance {abs(entry - stop):.5f}"
    return entry, None


async def loss_pause_until(conn: asyncpg.Connection, account_id):
    """Resume time after MAX_CONSEC_LOSSES straight losses, else None."""
    rows = await conn.fetch(
        """
        SELECT t.profit_loss, t.closed_at
        FROM trades t JOIN orders o ON o.id = t.order_id
        WHERE o.account_id = $1 AND t.profit_loss IS NOT NULL
        ORDER BY t.closed_at DESC LIMIT $2
        """,
        account_id, MAX_CONSEC_LOSSES,
    )
    n = 0
    for r in rows:
        if float(r["profit_loss"]) < 0:
            n += 1
        else:
            break
    if n < MAX_CONSEC_LOSSES or not rows:
        return None
    last_loss_at = rows[0]["closed_at"]
    if last_loss_at.tzinfo is None:
        last_loss_at = last_loss_at.replace(tzinfo=timezone.utc)
    return last_loss_at + timedelta(minutes=LOSS_COOLDOWN_MIN)


async def model_consensus(conn: asyncpg.Connection, pred: dict) -> int:
    """Distinct models (testing or active) agreeing on this signal recently."""
    inst_id = await conn.fetchval("SELECT id FROM instruments WHERE symbol = $1", pred["symbol"])
    if inst_id is None:
        return 0
    return await conn.fetchval(
        """
        SELECT COUNT(DISTINCT p2.model_id)
        FROM predictions p2
        JOIN ai_models m2 ON m2.id = p2.model_id
        WHERE p2.instrument_id = $1 AND p2.timeframe = $2
          AND p2.direction = $3 AND p2.status = 'active'
          AND p2.generated_at > NOW() - interval '10 minutes'
          AND m2.status IN ('testing', 'active')
        """,
        inst_id, pred["timeframe"], pred["direction"],
    )


async def daily_loss_breached(conn: asyncpg.Connection, account: dict, equity: float) -> bool:
    """True if today's realized P/L already exceeds the account's daily loss cap."""
    limit_pct = float(account.get("max_daily_loss_percent") or 0)
    if limit_pct <= 0 or equity <= 0:
        return False
    pnl = await conn.fetchval(
        """
        SELECT COALESCE(SUM(t.profit_loss), 0)
        FROM trades t JOIN orders o ON o.id = t.order_id
        WHERE o.account_id = $1
          AND t.closed_at >= date_trunc('day', NOW() AT TIME ZONE 'UTC')
        """,
        account["account_id"],
    )
    return float(pnl) <= -(equity * limit_pct / 100.0)


async def position_size(
    adapter,
    symbol: str,
    entry: float,
    sl: float,
    risk_percent: float,
    equity: float,
    max_risk_percent: float | None = None,
) -> float | None:
    """Volume so that hitting SL loses ~risk_percent of equity.

    The broker's minimum lot is used only if its loss at SL stays within
    max_risk_percent (default: risk_percent); otherwise the trade is skipped.
    """
    spec = await adapter.get_spec(symbol)
    if not spec or not spec.get("trade_tick_size") or not spec.get("trade_tick_value"):
        return None
    sl_dist = abs(entry - sl)
    if sl_dist <= 0:
        return None
    loss_per_lot = (sl_dist / spec["trade_tick_size"]) * spec["trade_tick_value"]
    if loss_per_lot <= 0:
        return None
    raw = (equity * risk_percent / 100.0) / loss_per_lot
    step = spec.get("volume_step") or 0.01
    volume_min = spec.get("volume_min") or 0.01
    volume = int(raw / step + 1e-9) * step
    if volume < volume_min:
        cap = risk_percent if max_risk_percent is None else max_risk_percent
        if volume_min * loss_per_lot > equity * cap / 100.0:
            return None
        volume = volume_min
    volume = min(volume, spec.get("volume_max") or 100.0, MAX_VOLUME)
    return round(volume, 8) if volume >= volume_min else None


async def execute_prediction(
    conn: asyncpg.Connection,
    pred: dict,
    account: dict,
    busy_symbols: set[str],
    scores: dict,
    open_count: int,
    bands: dict | None = None,
    news_events: list[dict] | None = (),
) -> str:
    symbol = pred["symbol"]
    account_id = str(account["account_id"])
    adapter = account["_adapter"]
    if symbol.upper().replace("/", "") in busy_symbols:
        return f"skip: position already open on {symbol}"
    if SHADOW:
        open_shadow = await conn.fetchval(
            "SELECT 1 FROM shadow_trades WHERE symbol = $1 AND closed_at IS NULL LIMIT 1", symbol
        )
        if open_shadow:
            return f"skip: shadow position already open on {symbol}"

    # Auto pair selection: bucket must prove itself on live evaluated signals
    n, acc = scores.get((symbol, pred["timeframe"]), (0, 0.0))
    if n < MIN_SAMPLES or acc < MIN_ACCURACY:
        return f"skip: {symbol} {pred['timeframe']} acc={acc:.0%} n={n} below gate"

    # Recheck the threshold after ranking before dispatch.
    raw_p = pred["probability_up"] if pred["direction"] == "BUY" else pred["probability_down"]
    p_dir = float(raw_p) if raw_p is not None else 0.0
    if p_dir < MIN_CONFIDENCE or p_dir > MAX_CONFIDENCE:
        return f"skip: confidence {p_dir:.2f} outside [{MIN_CONFIDENCE},{MAX_CONFIDENCE}]"
    if not valid_bracket(pred):
        return "skip: prediction has invalid stop-loss/take-profit bracket"

    # Confidence must have earned its keep: a band with enough history that
    # has been wrong too often is not traded at all.
    band = (bands or {}).get(confidence_band(p_dir), (0, 0.0))
    if band[0] >= MIN_SAMPLES and band[1] < MIN_ACCURACY:
        return f"skip: confidence band {p_dir:.2f} acc={band[1]:.0%} n={band[0]} below gate"

    if NEWS_BLACKOUT:
        if news_events is None:
            if NEWS_FAIL_CLOSED:
                return "skip: news calendar unavailable"
        else:
            event = news.blackout_event(
                symbol, datetime.now(timezone.utc), news_events, NEWS_BEFORE_MIN, NEWS_AFTER_MIN
            )
            if event:
                return (
                    f"skip: news blackout {event['currency']} {event['title']} "
                    f"at {event['time']:%H:%M} UTC"
                )

    if TREND_FILTER and not await trend_allows(conn, symbol, pred["timeframe"], pred["direction"]):
        return f"skip: trend filter ({pred['direction']} against EMA-50)"

    if MIN_MODELS > 1:
        n_models = await model_consensus(conn, pred)
        if n_models < MIN_MODELS:
            return f"skip: consensus {n_models}<{MIN_MODELS} models"

    account_info = account.get("_account_info")
    if account_info is None:
        account_info = await adapter.get_account_info(account_id)
    equity = float(account_info.get("equity") or 0.0) if account_info else 0.0
    if equity <= 0:
        return "skip: no equity"
    if await daily_loss_breached(conn, account, equity):
        return "skip: daily loss limit reached"
    if MAX_CONSEC_LOSSES > 0:
        resume_at = await loss_pause_until(conn, account["account_id"])
        if resume_at and resume_at > datetime.now(timezone.utc):
            return f"skip: {MAX_CONSEC_LOSSES} consecutive losses — paused until {resume_at:%H:%M} UTC"

    max_open = int(account.get("max_open_positions") or 3)
    if open_count >= max_open:
        return f"skip: max_open_positions ({open_count}>={max_open})"

    try:
        quote = await adapter.get_quote(account_id, symbol)
    except NotImplementedError:
        quote = None
    if SCALP_MODE:
        base = None
        if quote:
            try:
                base = float(quote["ask"]) if pred["direction"] == "BUY" else float(quote["bid"])
            except (KeyError, TypeError, ValueError):
                base = None
        if base is None or base <= 0:
            base = float(pred["entry_reference"])
        scalp_sl, scalp_tp = scalp_brackets(pred["direction"], base, pred.get("category"), symbol)
        pred = {**pred, "stop_loss": scalp_sl, "take_profit": scalp_tp}

    entry, reason = live_entry_gate(
        pred["direction"], float(pred["stop_loss"]), float(pred["take_profit"]), quote
    )
    if reason:
        return f"skip: {reason}"
    if entry is None:
        entry = float(pred["entry_reference"])

    max_risk = effective_max_risk(
        float(account.get("max_risk_percent") or 0.5), account.get("environment")
    )
    risk_percent = scaled_risk_percent(max_risk, (n, acc), band)
    volume = await position_size(
        adapter,
        symbol,
        entry,
        float(pred["stop_loss"]),
        risk_percent,
        equity,
        max_risk_percent=max_risk,
    )
    if volume is None:
        return f"skip: could not size position within {max_risk:.2f}% risk"

    if SHADOW:
        await conn.execute(
            """
            INSERT INTO shadow_trades (id, prediction_id, symbol, timeframe, direction, volume,
                                       entry_price, stop_loss, take_profit, confidence, risk_percent)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
            """,
            uuid.uuid4(), pred["id"], symbol, pred["timeframe"], pred["direction"], volume,
            entry, float(pred["stop_loss"]),
            float(pred["take_profit"]) if pred.get("take_profit") else None,
            p_dir, risk_percent,
        )
        return (
            f"SHADOW {pred['direction']} {volume} {symbol} probability={p_dir:.3f} "
            f"risk={risk_percent:.2f}% @ {entry}"
        )

    order_id = uuid.uuid4()
    inst_id = await conn.fetchval("SELECT id FROM instruments WHERE symbol = $1", symbol)
    if inst_id is None:
        return "skip: unknown instrument"

    await conn.execute(
        """
        INSERT INTO orders (id, user_id, account_id, prediction_id, instrument_id,
                            side, volume, order_type, status, idempotency_key, created_at)
        VALUES ($1,$2,$3,$4,$5,$6,$7,'market','pending',$8,NOW())
        """,
        order_id, account["user_id"], account["account_id"], pred["id"], inst_id,
        pred["direction"], volume, f"nexus-{order_id}",
    )

    result = await dispatch_market_order(
        symbol=symbol,
        side=pred["direction"],
        volume=volume,
        sl=float(pred["stop_loss"]),
        tp=float(pred["take_profit"]) if pred.get("take_profit") else None,
        platform=account["platform"],
        account_id=account_id,
        order_id=str(order_id),
    )

    if result.ok:
        if account["platform"] == "mt4":
            await conn.execute(
                "UPDATE orders SET status='submitted' WHERE id=$1",
                order_id,
            )
            return (
                f"QUEUED {pred['direction']} {volume} {symbol} probability={p_dir:.3f} "
                f"entry_reference={pred['entry_reference']} for MT4 EA"
            )
        await conn.execute(
            "UPDATE orders SET status='filled', broker_order_reference=$2 WHERE id=$1",
            order_id, result.broker_ref,
        )
        await conn.execute(
            """
            INSERT INTO trades (id, order_id, entry_price, stop_loss, take_profit, opened_at)
            VALUES ($1,$2,$3,$4,$5,NOW())
            """,
            uuid.uuid4(), order_id, result.price, pred["stop_loss"], pred.get("take_profit"),
        )
        # Pay-per-usage: consume a credit when the user has no active paid plan.
        await conn.execute(
            """
            UPDATE user_subscriptions us
            SET usage_credits = GREATEST(0, us.usage_credits - 1), updated_at = NOW()
            FROM subscription_plans sp
            WHERE sp.slug = us.plan_slug
              AND us.user_id = $1
              AND us.usage_credits > 0
              AND NOT (sp.live_execution AND us.status = 'active'
                       AND (us.expires_at IS NULL OR us.expires_at > NOW()))
            """,
            account["user_id"],
        )
        return (
            f"FILLED {pred['direction']} {volume} {symbol} probability={p_dir:.3f} "
            f"risk={risk_percent:.2f}% @ {result.price} ticket={result.broker_ref}"
        )

    await conn.execute(
        "UPDATE orders SET status='rejected', error=$2 WHERE id=$1",
        order_id, (result.error or "unknown")[:1000],
    )
    return (
        f"REJECTED {pred['direction']} {symbol} probability={p_dir:.3f} "
        f"entry_reference={pred['entry_reference']}: {result.error}"
    )


async def update_shadow_positions(conn: asyncpg.Connection, account: dict) -> list[str]:
    """Close open shadow trades whose SL/TP (or timeout) the live quote has hit.

    Conservative fills: a BUY shadow opened at ask closes at bid, so spread
    cost is real. If neither SL nor TP is hit the position rides until the
    timeout, then closes at market.
    """
    rows = await conn.fetch(
        "SELECT * FROM shadow_trades WHERE closed_at IS NULL ORDER BY opened_at"
    )
    if not rows:
        return []
    adapter = account["_adapter"]
    account_id = str(account["account_id"])
    outcomes = []
    now = datetime.now(timezone.utc)
    for row in rows:
        symbol = row["symbol"]
        try:
            quote = await adapter.get_quote(account_id, symbol)
            bid, ask = float(quote["bid"]), float(quote["ask"])
        except Exception:  # noqa: BLE001
            continue
        is_buy = row["direction"] == "BUY"
        px = bid if is_buy else ask  # the price we could close at right now
        entry = float(row["entry_price"])
        sl = float(row["stop_loss"]) if row["stop_loss"] is not None else None
        tp = float(row["take_profit"]) if row["take_profit"] is not None else None

        exit_price = None
        reason = None
        if is_buy:
            if sl is not None and bid <= sl:
                exit_price, reason = sl, "sl"
            elif tp is not None and bid >= tp:
                exit_price, reason = tp, "tp"
        else:
            if sl is not None and ask >= sl:
                exit_price, reason = sl, "sl"
            elif tp is not None and ask <= tp:
                exit_price, reason = tp, "tp"
        if exit_price is None and (now - row["opened_at"]).total_seconds() > SHADOW_TIMEOUT_HOURS * 3600:
            exit_price, reason = px, "timeout"
        if exit_price is None:
            continue

        spec = await adapter.get_spec(symbol)
        if spec and spec.get("trade_tick_size") and spec.get("trade_tick_value"):
            sign = 1.0 if is_buy else -1.0
            pnl = sign * (exit_price - entry) / spec["trade_tick_size"] * spec["trade_tick_value"] * float(row["volume"])
        else:
            pnl = 0.0
        await conn.execute(
            """
            UPDATE shadow_trades SET closed_at = NOW(), exit_price = $2,
                   profit_loss = $3, exit_reason = $4
            WHERE id = $1
            """,
            row["id"], exit_price, round(pnl, 4), reason,
        )
        outcomes.append(
            f"SHADOW-CLOSE {row['direction']} {row['volume']} {symbol} @ {exit_price} "
            f"pnl={pnl:+.2f} ({reason})"
        )
        try:
            alerter.send(
                f"NEXUS shadow close: {row['direction']} {symbol} pnl {pnl:+.2f} ({reason})"
            )
        except Exception:  # noqa: BLE001
            pass
    return outcomes


async def scan_once(conn: asyncpg.Connection) -> list[str]:
    if not SHADOW and not (_env_bool("TRADING_ENABLED") and os.environ.get("EXECUTION_MODE") == "automatic"):
        return ["gated: TRADING_ENABLED/EXECUTION_MODE"]

    configured_accounts = await enabled_accounts(conn)
    if not configured_accounts:
        return ["gated: no enabled broker accounts"]

    outcomes = []
    accounts = []
    for account in configured_accounts:
        account_id = str(account["account_id"])
        try:
            adapter = bridge_service.for_platform(account["platform"])
            if account["platform"] == "mt5" and USE_GLOBAL_MT5_BRIDGE:
                credentials = {}
            else:
                credentials = decrypt_credentials(account.get("broker_credentials_encrypted"))
            credentials.setdefault(
                "environment",
                "live" if account.get("environment") == "live" else "practice",
            )
            account_info = await adapter.connect(account_id, credentials)
            gate = account_trading_gate(account["platform"], account_info) or login_mismatch(
                account, account_info
            )
            if gate:
                outcomes.append(f"gated: {gate} for account {account_id}")
                continue
            account["_adapter"] = adapter
            account["_account_info"] = account_info
            accounts.append(account)
        except Exception as exc:  # noqa: BLE001
            outcomes.append(
                f"gated: {account['platform']} account {account_id} bridge unavailable: {exc}"
            )
    if not accounts:
        return outcomes or ["gated: no configured broker bridges"]

    preds = rank_predictions(await candidate_predictions(conn))
    no_candidate_reason = (
        f"no candidates above probability threshold {MIN_CONFIDENCE:.2f}"
        if not preds
        else None
    )

    exit_signals = await adverse_exit_predictions(conn)

    try:
        positions_by_account = await open_positions_by_account(accounts)
    except Exception as exc:  # noqa: BLE001
        return outcomes + [f"gated: could not read broker positions: {exc}"]
    busy_by_account = {
        account_id: {
            position.get("symbol", "").upper().replace("/", "")
            for position in positions
            if position.get("symbol")
        }
        for account_id, positions in positions_by_account.items()
    }
    open_count_by_account = {
        account_id: len(positions) for account_id, positions in positions_by_account.items()
    }

    if SHADOW:
        for account in accounts:
            try:
                outcomes.extend(await update_shadow_positions(conn, account))
            except Exception as e:  # noqa: BLE001
                outcomes.append(f"shadow update error: {e}")

    scores = await symbol_scores(conn)
    bands = await band_scores(conn)
    news_events = await news.load_events(NEWS_URL, NEWS_IMPACTS) if NEWS_BLACKOUT else []

    for account in accounts:
        account_id = str(account["account_id"])
        open_positions = positions_by_account[account_id]
        outcomes.extend(
            await close_adverse_positions(conn, account, open_positions, exit_signals)
        )
        positions_by_account[account_id] = [
            position
            for position in open_positions
            if not position.get("_nexus_closed")
        ]
        busy_by_account[account_id] = {
            str(position.get("symbol", "")).upper().replace("/", "")
            for position in positions_by_account[account_id]
            if position.get("symbol")
        }
        open_count_by_account[account_id] = len(positions_by_account[account_id])

    if no_candidate_reason:
        return outcomes + [no_candidate_reason]

    for account in accounts:
        account_id = str(account["account_id"])
        for pred in preds:
            try:
                outcome = await execute_prediction(
                    conn,
                    pred,
                    account,
                    busy_by_account[account_id],
                    scores,
                    open_count_by_account[account_id],
                    bands,
                    news_events,
                )
                outcomes.append(outcome)
            except Exception as e:  # noqa: BLE001
                outcomes.append(f"error {pred['symbol']}: {e}")
                break
            if not outcome.startswith("skip:"):
                break
    return outcomes


async def adverse_exit_predictions(conn: asyncpg.Connection) -> list[dict]:
    """Fetch fresh directional predictions used to protect existing positions."""
    rows = await conn.fetch(
        """
        SELECT p.direction, p.probability_up, p.probability_down,
               p.generated_at, i.symbol
        FROM predictions p
        JOIN instruments i ON i.id = p.instrument_id
        LEFT JOIN ai_models m ON m.id = p.model_id
        WHERE p.status = 'active'
          AND p.direction IN ('BUY', 'SELL')
          AND p.generated_at > NOW() - make_interval(mins => $1)
          AND (m.id IS NULL OR m.status = ANY($2::text[]))
          AND i.category = ANY($3::text[])
          AND i.enabled = TRUE
        ORDER BY p.generated_at DESC
        """,
        MAX_AGE_MIN,
        list(MODEL_STATUSES),
        list(CATEGORIES),
    )
    return [dict(row) for row in rows]


async def close_adverse_positions(
    conn: asyncpg.Connection,
    account: dict,
    positions: list[dict],
    predictions: list[dict],
) -> list[str]:
    """Close positions with a fresh high-confidence opposite signal."""
    if not positions:
        return []
    account_id = str(account["account_id"])
    orders = await conn.fetch(
        """
        SELECT o.id, o.side, o.created_at, o.broker_order_reference, i.symbol
        FROM orders o
        JOIN instruments i ON i.id = o.instrument_id
        LEFT JOIN trades t ON t.order_id = o.id
        WHERE o.account_id = $1 AND o.status = 'filled'
          AND (t.id IS NULL OR t.closed_at IS NULL)
        ORDER BY o.created_at DESC
        """,
        account["account_id"],
    )
    outcomes = []
    for position in positions:
        symbol = str(position.get("symbol", "")).upper().replace("/", "")
        side = str(position.get("type", "")).upper()
        matching = [
            order
            for order in orders
            if str(order["symbol"]).upper().replace("/", "") == symbol
            and str(order["side"]).upper() == side
        ]
        ticket = str(position.get("ticket", ""))
        exact = [row for row in matching if str(row["broker_order_reference"] or "") == ticket]
        if exact:
            matching = exact
        if len(matching) != 1:
            if matching:
                outcomes.append(f"skip auto-close {symbol}: ambiguous open order mapping")
            continue
        order = matching[0]
        reversal = adverse_signal_for_position(position, order["created_at"], predictions)
        if reversal is None:
            continue
        result = await dispatch_close(
            position["ticket"], platform=account["platform"], account_id=account_id
        )
        if not result.ok:
            outcomes.append(f"AUTO-CLOSE-REJECTED {symbol}: {result.error}")
            continue
        await conn.execute("UPDATE orders SET status = 'closed' WHERE id = $1", order["id"])
        await conn.execute(
            "UPDATE trades SET exit_price = $2, closed_at = NOW() WHERE order_id = $1",
            order["id"],
            result.price,
        )
        position["_nexus_closed"] = True
        probability = directional_probability(reversal)
        outcomes.append(
            f"AUTO-CLOSED {side} {symbol} ticket={ticket} reason=opposite-signal "
            f"probability={probability:.3f}"
        )
    return outcomes


async def main() -> None:
        if not ENABLED:
            print("EXECUTOR_ENABLED=false — exiting. Set it true to run the loop.")
            return
        conn = None
        print(f"[executor] scanning every {INTERVAL}s (models: {MODEL_STATUSES})")
        while True:
            cycle_started = asyncio.get_running_loop().time()
            try:
                if conn is None or conn.is_closed():
                    conn = await asyncpg.connect(_dsn())
                for line in await scan_once(conn):
                    timestamp = datetime.now(timezone.utc).isoformat()
                    print(f"[executor] {timestamp} {line}", flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"[executor] scan error: {e}", flush=True)
                if conn is not None and conn.is_closed():
                    conn = None
            elapsed = asyncio.get_running_loop().time() - cycle_started
            if elapsed > 2.0:
                print(f"[executor] slow scan: {elapsed:.3f}s", flush=True)
            await asyncio.sleep(max(0.0, INTERVAL - elapsed))


if __name__ == "__main__":
    asyncio.run(main())
