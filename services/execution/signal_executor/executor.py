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
    EXECUTOR_INTERVAL       seconds between scans (default 30)
    EXECUTOR_MODEL_STATUSES comma-separated ai_models.status allowed
                            (default "active" — conservative)
    EXECUTOR_MAX_AGE_MIN    ignore predictions older than this (default 15)
    EXECUTOR_LOSS_COOLDOWN_MIN  pause this many minutes after N consecutive
                            losses before auto-resuming (default 60)
"""

import asyncio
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
from execution.gateway.gateway import dispatch_market_order  # noqa: E402

ENABLED = os.environ.get("EXECUTOR_ENABLED", "false").lower() == "true"
INTERVAL = int(os.environ.get("EXECUTOR_INTERVAL", "30"))
MODEL_STATUSES = tuple(
    s.strip() for s in os.environ.get("EXECUTOR_MODEL_STATUSES", "active").split(",") if s.strip()
)
MAX_AGE_MIN = int(os.environ.get("EXECUTOR_MAX_AGE_MIN", "15"))
MAX_VOLUME = float(os.environ.get("EXECUTOR_MAX_VOLUME", "0.5"))
MIN_CONFIDENCE = float(os.environ.get("EXECUTOR_MIN_CONFIDENCE", "0.55"))
# Live data shows >=0.75 confidence is miscalibrated (31% acc) — cap it.
MAX_CONFIDENCE = float(os.environ.get("EXECUTOR_MAX_CONFIDENCE", "0.75"))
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


def _dsn() -> str:
    return os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")


def _env_bool(name: str) -> bool:
    return os.environ.get(name, "false").lower() == "true"


async def enabled_accounts(conn: asyncpg.Connection) -> list[dict]:
    """Accounts opted into automation, joined with their risk settings."""
    return [
        dict(r)
        for r in await conn.fetch(
            """
            SELECT ta.id AS account_id, ta.user_id, ta.platform,
                   ta.environment, ta.broker_credentials_encrypted,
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
        )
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
               p.timeframe, i.symbol, m.status AS model_status
        FROM predictions p
        JOIN instruments i ON i.id = p.instrument_id
        LEFT JOIN ai_models m ON m.id = p.model_id
        WHERE p.status = 'active'
          AND p.direction IN ('BUY', 'SELL')
          AND p.stop_loss IS NOT NULL
          AND p.generated_at > NOW() - make_interval(mins => $1)
          AND (m.id IS NULL OR m.status = ANY($2::text[]))
          AND NOT EXISTS (
              SELECT 1 FROM orders o WHERE o.prediction_id = p.id
          )
        ORDER BY p.generated_at DESC
        """,
        MAX_AGE_MIN,
        list(MODEL_STATUSES),
    )
    return [dict(r) for r in rows]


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
) -> float | None:
    """Volume so that hitting SL loses ~risk_percent of equity."""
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
    volume = int(raw / step) * step
    volume = max(spec.get("volume_min") or 0.01, min(volume, spec.get("volume_max") or 100.0))
    volume = min(volume, MAX_VOLUME)
    return round(volume, 8) if volume >= (spec.get("volume_min") or 0.01) else None


async def execute_prediction(
    conn: asyncpg.Connection,
    pred: dict,
    account: dict,
    busy_symbols: set[str],
    scores: dict,
    open_count: int,
) -> str:
    symbol = pred["symbol"]
    account_id = str(account["account_id"])
    adapter = account["_adapter"]
    if symbol.upper().replace("/", "") in busy_symbols:
        return f"skip: position already open on {symbol}"

    # Auto pair selection: bucket must prove itself on live evaluated signals
    n, acc = scores.get((symbol, pred["timeframe"]), (0, 0.0))
    if n < MIN_SAMPLES or acc < MIN_ACCURACY:
        return f"skip: {symbol} {pred['timeframe']} acc={acc:.0%} n={n} below gate"

    # Confidence band — live eval shows >=0.75 is miscalibrated
    raw_p = pred["probability_up"] if pred["direction"] == "BUY" else pred["probability_down"]
    p_dir = float(raw_p) if raw_p is not None else 0.0
    if p_dir < MIN_CONFIDENCE or p_dir > MAX_CONFIDENCE:
        return f"skip: confidence {p_dir:.2f} outside [{MIN_CONFIDENCE},{MAX_CONFIDENCE}]"

    if TREND_FILTER and not await trend_allows(conn, symbol, pred["timeframe"], pred["direction"]):
        return f"skip: trend filter ({pred['direction']} against EMA-50)"

    if MIN_MODELS > 1:
        n_models = await model_consensus(conn, pred)
        if n_models < MIN_MODELS:
            return f"skip: consensus {n_models}<{MIN_MODELS} models"

    account_info = await adapter.get_account_info(account_id)
    equity = float(account_info["equity"]) if account_info and account_info.get("equity") else 0.0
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

    volume = await position_size(
        adapter,
        symbol,
        float(pred["entry_reference"]),
        float(pred["stop_loss"]),
        float(account.get("max_risk_percent") or 0.5),
        equity,
    )
    if volume is None:
        return "skip: could not size position"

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
            return f"QUEUED {pred['direction']} {volume} {symbol} for MT4 EA"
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
        return f"FILLED {pred['direction']} {volume} {symbol} @ {result.price} ticket={result.broker_ref}"

    await conn.execute(
        "UPDATE orders SET status='rejected', error=$2 WHERE id=$1",
        order_id, (result.error or "unknown")[:1000],
    )
    return f"REJECTED {symbol}: {result.error}"


async def scan_once(conn: asyncpg.Connection) -> list[str]:
    if not (_env_bool("TRADING_ENABLED") and os.environ.get("EXECUTION_MODE") == "automatic"):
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
            credentials = decrypt_credentials(account.get("broker_credentials_encrypted"))
            credentials.setdefault(
                "environment",
                "live" if account.get("environment") == "live" else "practice",
            )
            await adapter.connect(account_id, credentials)
            account["_adapter"] = adapter
            accounts.append(account)
        except Exception as exc:  # noqa: BLE001
            outcomes.append(
                f"gated: {account['platform']} account {account_id} bridge unavailable: {exc}"
            )
    if not accounts:
        return outcomes or ["gated: no configured broker bridges"]

    preds = await candidate_predictions(conn)
    if not preds:
        return outcomes + ["no candidates"]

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

    scores = await symbol_scores(conn)
    # Highest win-rate pairs first so proven buckets get the limited slots.
    preds.sort(
        key=lambda p: (
            scores.get((p["symbol"], p["timeframe"]), (0, 0.0))[1],
            scores.get((p["symbol"], p["timeframe"]), (0, 0.0))[0],
        ),
        reverse=True,
    )
    for pred in preds:
        for account in accounts:
            account_id = str(account["account_id"])
            try:
                outcome = await execute_prediction(
                    conn,
                    pred,
                    account,
                    busy_by_account[account_id],
                    scores,
                    open_count_by_account[account_id],
                )
                outcomes.append(outcome)
                if outcome.startswith("FILLED"):
                    sym = pred["symbol"].upper().replace("/", "")
                    busy_by_account[account_id].add(sym)
                    open_count_by_account[account_id] += 1
            except Exception as e:  # noqa: BLE001
                outcomes.append(f"error {pred['symbol']}: {e}")
    return outcomes


async def main() -> None:
        if not ENABLED:
            print("EXECUTOR_ENABLED=false — exiting. Set it true to run the loop.")
            return
        conn = await asyncpg.connect(_dsn())
        print(f"[executor] scanning every {INTERVAL}s (models: {MODEL_STATUSES})")
        while True:
            try:
                for line in await scan_once(conn):
                    print(f"[executor] {line}", flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"[executor] scan error: {e}", flush=True)
            await asyncio.sleep(INTERVAL)


if __name__ == "__main__":
    asyncio.run(main())
