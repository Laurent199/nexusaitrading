"""External signal intake — the pivoted product core.

TradingView alerts (or any external source) POST a signal here; Nexus executes
it through the full institutional risk pipeline: broker permission gates,
daily loss limit, position limits, spread/bracket validation, news blackout,
and risk-based position sizing. Nexus makes no prediction claims — it is the
execution and risk layer for the user's own signals.

Endpoints:
  POST /trading/webhook-token   (JWT) create/rotate the per-account secret
  GET  /trading/webhook-token   (JWT) fetch current token + usage
  POST /trading/signal-webhook/{token}  (public) execute a signal
"""

import sys
import asyncio
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

import asyncpg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

_REPO = Path(__file__).resolve().parents[4]
for _p in (_REPO / "services", _REPO / "apps" / "api"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from app.config import get_settings  # noqa: E402
from app.dependencies import get_current_user, get_db  # noqa: E402
from app.models import User  # noqa: E402
from app.models.trading import ExecutionSetting, TradingAccount  # noqa: E402
from app.security.broker_credentials import decrypt_credentials  # noqa: E402
from app.services import execution_client  # noqa: E402

from execution.signal_executor.executor import (  # noqa: E402
    account_trading_gate,
    effective_max_risk,
    live_entry_gate,
    login_mismatch,
    position_size,
)
from execution.signal_executor import news as news_mod  # noqa: E402
from execution.gateway.gateway import dispatch_market_order  # noqa: E402
from execution import alerter  # noqa: E402

router = APIRouter()

NEWS_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
async def _none():
    return None


NEWS_BEFORE_MIN, NEWS_AFTER_MIN = 30, 30
_news_cache: dict = {"at": 0.0, "events": None}


async def db_news_events(conn) -> list[dict] | None:
    """High-impact events from the DB (synced by the local news-sync service).
    None when the sync is stale (>24h) so callers fail closed."""
    freshness = await conn.fetchval("SELECT MAX(fetched_at) FROM news_events")
    if freshness is None:
        return None
    if freshness.tzinfo is None:
        freshness = freshness.replace(tzinfo=timezone.utc)
    if (datetime.now(timezone.utc) - freshness).total_seconds() > 24 * 3600:
        return None
    rows = await conn.fetch(
        "SELECT currency, title, impact, event_time FROM news_events WHERE impact = 'High'"
    )
    return [
        {"currency": r["currency"], "title": r["title"], "impact": r["impact"],
         "time": r["event_time"] if r["event_time"].tzinfo else r["event_time"].replace(tzinfo=timezone.utc)}
        for r in rows
    ]


async def pg_conn():
    dsn = get_settings().effective_database_url.replace("postgresql+asyncpg://", "postgresql://")
    return await asyncpg.connect(dsn, statement_cache_size=0)


def normalize_symbol(raw: str) -> str:
    s = raw.upper().replace("/", "").strip()
    return f"{s[:3]}/{s[3:]}" if len(s) == 6 else s


ROLLOVER_BLACKOUT = os.environ.get("WEBHOOK_ROLLOVER_BLACKOUT", "true").lower() == "true"
CONFLUENCE_ENABLED = os.environ.get("WEBHOOK_CONFLUENCE", "true").lower() == "true"


def session_block(now: datetime) -> str | None:
    """Rollover hour (21:00-22:00 UTC) is when spreads blow out, liquidity vanishes,
    and swap charges apply — the worst hour of the day to enter anything."""
    if not ROLLOVER_BLACKOUT:
        return None
    if now.hour == 21:
        return "rollover hour (21-22 UTC): spreads widen and liquidity thins"
    return None


def ema(values: list[float], period: int) -> float:
    k = 2.0 / (period + 1)
    e = values[0]
    for v in values[1:]:
        e = v * k + e * (1 - k)
    return e


async def confluence_veto(adapter, account_id: str, symbol: str, direction: str) -> str | None:
    """Multi-timeframe confluence: refuse entries against the H1 trend (EMA-50).
    The M15/micro picture can look perfect while the hourly tide is against you —
    that conflict is exactly where coin-flip entries come from."""
    try:
        rows = await adapter.get_historical_data(account_id, symbol, "H1", 80)
    except Exception:  # noqa: BLE001
        return None  # data unavailable: don't block on missing evidence
    if not rows or len(rows) < 55:
        return None
    closes = [float(r["close"]) for r in rows]
    e50 = ema(closes, 50)
    last = closes[-1]
    if direction == "BUY" and last < e50:
        return f"H1 confluence veto: BUY against H1 trend (price {last:.5f} < EMA-50 {e50:.5f})"
    if direction == "SELL" and last > e50:
        return f"H1 confluence veto: SELL against H1 trend (price {last:.5f} > EMA-50 {e50:.5f})"
    return None


class SignalIn(BaseModel):
    symbol: str
    direction: str
    stop_loss: float | None = None
    take_profit: float | None = None
    risk_percent: float | None = None
    force: bool = False  # skip the H1 confluence veto


@router.post("/webhook-token")
async def rotate_webhook_token(
    account_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = await db.get(TradingAccount, account_id)
    if account is None or account.user_id != user.id:
        raise HTTPException(404, "Account not found")
    token = uuid.uuid4().hex + uuid.uuid4().hex[:8]
    account.webhook_token = token
    await db.commit()
    return {"webhook_token": token, "account_id": str(account_id)}


@router.get("/webhook-token")
async def get_webhook_token(
    account_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = await db.get(TradingAccount, account_id)
    if account is None or account.user_id != user.id:
        raise HTTPException(404, "Account not found")
    if not account.webhook_token:
        raise HTTPException(404, "No token yet - POST to create one")
    return {
        "webhook_token": account.webhook_token,
        "url_example": f"/api/v1/trading/signal-webhook/{account.webhook_token}",
        "payload_example": {"symbol": "XAUUSD", "direction": "BUY"},
    }


@router.post("/signal-webhook/{token}")
async def execute_signal(token: str, body: SignalIn, db: AsyncSession = Depends(get_db)):
    try:
        return await _execute_signal(token, body, db)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - surface diagnosis instead of bare 500
        raise HTTPException(500, f"signal execution error: {type(exc).__name__}: {exc}") from exc


async def _execute_signal(token: str, body: SignalIn, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(TradingAccount).where(TradingAccount.webhook_token == token))
    account = result.scalar_one_or_none()
    if account is None:
        raise HTTPException(404, "unknown webhook token")

    direction = body.direction.upper()
    if direction not in ("BUY", "SELL"):
        raise HTTPException(422, "direction must be BUY or SELL")
    symbol_db = normalize_symbol(body.symbol)

    if account.environment == "live":
        from app.services import billing_service
        sub = await billing_service.get_subscription(db, account.user_id)
        if not (sub["live_execution"] or (sub["usage_credits"] or 0) > 0):
            raise HTTPException(402, "live execution requires an active plan or usage credits")

    settings_row = await db.scalar(
        select(ExecutionSetting).where(ExecutionSetting.account_id == account.id)
    )
    max_risk = float(settings_row.max_risk_percent) if settings_row and settings_row.max_risk_percent else 1.0
    if body.risk_percent:
        max_risk = min(max_risk, float(body.risk_percent))
    max_positions = int(settings_row.max_open_positions) if settings_row and settings_row.max_open_positions else 3

    adapter = execution_client.bridge_service.for_platform(account.platform)
    credentials = decrypt_credentials(account.broker_credentials_encrypted)
    if account.account_reference:
        credentials.setdefault("account_number", account.account_reference)
    credentials.setdefault("environment", "live" if account.environment == "live" else "practice")
    await adapter.connect(str(account.id), credentials)

    account_info = await adapter.get_account_info(str(account.id))
    gate = account_trading_gate(account.platform, account_info)
    if gate:
        raise HTTPException(503, f"broker gate: {gate}")
    mismatch = login_mismatch({"account_reference": account.account_reference}, account_info)
    if mismatch:
        raise HTTPException(503, f"broker gate: {mismatch}")
    equity = float(account_info["equity"])

    need_candles = body.stop_loss is None or body.take_profit is None
    positions, quote, rows = await asyncio.gather(
        adapter.get_positions(str(account.id)),
        adapter.get_quote(str(account.id), symbol_db),
        adapter.get_historical_data(str(account.id), symbol_db, "M15", 60) if need_candles else _none(),
    )
    if len(positions) >= max_positions:
        raise HTTPException(429, f"max open positions reached ({max_positions})")
    noslash = symbol_db.replace("/", "").upper()
    if any(str(p.get("symbol", "")).upper().replace("/", "") == noslash for p in positions):
        raise HTTPException(409, f"position already open on {symbol_db}")

    conn = await pg_conn()
    try:
        if settings_row and settings_row.max_daily_loss_percent:
            day_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            pnl = await conn.fetchval(
                """
                SELECT COALESCE(SUM(t.profit_loss), 0)
                FROM trades t JOIN orders o ON o.id = t.order_id
                WHERE o.account_id = $1 AND t.closed_at >= $2
                """,
                account.id, day_start,
            )
            if float(pnl) <= -(equity * float(settings_row.max_daily_loss_percent) / 100.0):
                raise HTTPException(429, "daily loss limit reached - trading paused until tomorrow")

        events = await db_news_events(conn)
        if events is None:
            raise HTTPException(503, "news calendar unavailable - refusing to trade blind")
        event = news_mod.blackout_event(symbol_db, datetime.now(timezone.utc), events, NEWS_BEFORE_MIN, NEWS_AFTER_MIN)
        if event:
            raise HTTPException(429, f"news blackout: {event['currency']} {event['title']} at {event['time']:%H:%M} UTC")

        block = session_block(datetime.now(timezone.utc))
        if block:
            raise HTTPException(429, f"session filter: {block}")
        if CONFLUENCE_ENABLED and not body.force:
            veto = await confluence_veto(adapter, str(account.id), symbol_db, direction)
            if veto:
                raise HTTPException(422, f"{veto} — pass force=true to override")

        sl, tp = body.stop_loss, body.take_profit
        if sl is None or tp is None:
            if not rows or len(rows) < 20:
                raise HTTPException(422, "no SL/TP provided and not enough candles to compute ATR bracket")
            trs = []
            for i in range(1, len(rows)):
                h, lo, pc = float(rows[i]["high"]), float(rows[i]["low"]), float(rows[i - 1]["close"])
                trs.append(max(h - lo, abs(h - pc), abs(lo - pc)))
            atr_val = sum(trs[-14:]) / 14
            try:
                ref = float(quote["ask"] if direction == "BUY" else quote["bid"])
            except (KeyError, TypeError):
                ref = float(rows[-1]["close"])
            if direction == "BUY":
                sl = sl or ref - 1.5 * atr_val
                tp = tp or ref + 3.0 * atr_val
            else:
                sl = sl or ref + 1.5 * atr_val
                tp = tp or ref - 3.0 * atr_val

        entry, skip = live_entry_gate(direction, float(sl), float(tp), quote)
        if skip:
            raise HTTPException(422, f"entry rejected: {skip}")
        if entry is None:
            raise HTTPException(503, "live quote unavailable")

        # user-directed signals are governed by the account's own max_risk_percent setting;
        # the LIVE_MAX_RISK_PERCENT hard cap applies to autonomous AI execution only
        volume = await position_size(adapter, symbol_db, entry, float(sl), max_risk, equity)
        if not volume:
            raise HTTPException(422, "minimum broker lot would exceed configured risk - trade refused")

        order_id = uuid.uuid4()
        inst_id = await conn.fetchval("SELECT id FROM instruments WHERE symbol = $1", symbol_db)
        await conn.execute(
            """
            INSERT INTO orders (id, user_id, account_id, prediction_id, instrument_id,
                                side, volume, order_type, status, idempotency_key, created_at)
            VALUES ($1,$2,$3,NULL,$4,$5,$6,'market','pending',$7,NOW())
            """,
            order_id, account.user_id, account.id, inst_id, direction, volume, f"webhook-{order_id}",
        )

        result = await dispatch_market_order(
            symbol=symbol_db, side=direction, volume=volume, sl=float(sl), tp=float(tp),
            platform=account.platform, account_id=str(account.id), order_id=str(order_id),
        )
        if result.ok:
            await conn.execute(
                "UPDATE orders SET status='filled', broker_order_reference=$2 WHERE id=$1",
                order_id, result.broker_ref,
            )
            await conn.execute(
                """
                INSERT INTO trades (id, order_id, entry_price, stop_loss, take_profit, opened_at)
                VALUES ($1,$2,$3,$4,$5,NOW())
                """,
                uuid.uuid4(), order_id, result.price, float(sl), float(tp),
            )
            alerter.send(f"NEXUS signal filled: {direction} {volume} {symbol_db} @ {result.price} SL {sl:.2f} TP {tp:.2f}")
            return {
                "status": "filled", "symbol": symbol_db, "direction": direction,
                "volume": volume, "entry": result.price, "sl": sl, "tp": tp,
                "risk_percent": max_risk, "ticket": result.broker_ref,
            }
        await conn.execute(
            "UPDATE orders SET status='rejected', error=$2 WHERE id=$1",
            order_id, (result.error or "unknown")[:1000],
        )
        raise HTTPException(502, f"broker rejected order: {result.error}")
    finally:
        await conn.close()
