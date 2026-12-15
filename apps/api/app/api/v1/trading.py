import asyncio
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_db
from app.models import Instrument, User
from app.models.trading import ExecutionSetting, Order, Trade, TradingAccount
from app.schemas.trading import OrderOut, OrderRequest
from app.security.broker_credentials import decrypt_credentials
from app.services import execution_client
from app.services.risk_service import RiskRejection, check_order_request

router = APIRouter()


async def _get_owned_account(db: AsyncSession, user: User, account_id: uuid.UUID) -> TradingAccount:
    account = await db.get(TradingAccount, account_id)
    if account is None or account.user_id != user.id:
        raise HTTPException(404, "Account not found")
    return account


async def _account_adapter(account: TradingAccount):
    adapter = execution_client.bridge_service.for_platform(account.platform)
    credentials = decrypt_credentials(account.broker_credentials_encrypted)
    if account.account_reference:
        credentials.setdefault("account_number", account.account_reference)
    credentials.setdefault(
        "environment", "live" if account.environment == "live" else "practice"
    )
    await adapter.connect(str(account.id), credentials)
    return adapter


@router.post("/execute", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
async def execute_order(
    body: OrderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = await _get_owned_account(db, user, body.account_id)
    if body.platform and execution_client.normalize_platform(body.platform) != account.platform:
        raise HTTPException(422, "platform must match the selected trading account")
    if account.environment == "live":
        from app.services import billing_service

        sub = await billing_service.get_subscription(db, user.id)
        if not (sub["live_execution"] or (sub["usage_credits"] or 0) > 0):
            raise HTTPException(
                402,
                "Live trading requires an active Pro/Elite/Institutional plan "
                "or usage credits — upgrade at /pricing",
            )
    try:
        broker = await _account_adapter(account)
    except Exception as exc:
        raise HTTPException(503, f"{account.platform.upper()} account is unavailable: {exc}") from exc
    exec_settings = await db.scalar(
        select(ExecutionSetting)
        .where(ExecutionSetting.account_id == account.id)
        .with_for_update()
    )
    if not body.manual:
        # Signal-driven order: full automation gates apply
        try:
            check_order_request(exec_settings)
        except RiskRejection as e:
            raise HTTPException(status.HTTP_403_FORBIDDEN, e.reason)
    else:
        # User-initiated order: automation flags don't apply, but the
        # account-level daily loss limit still does.
        if exec_settings is None:
            exec_settings = ExecutionSetting(account_id=account.id)

    max_positions = int(
        exec_settings.max_open_positions
        if exec_settings and exec_settings.max_open_positions is not None
        else 3
    )
    open_positions = await db.scalar(
        select(func.count(Order.id)).where(
            Order.account_id == account.id,
            Order.status.in_(("pending", "submitted", "filled")),
        )
    )
    if int(open_positions or 0) >= max_positions:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Maximum open positions reached ({max_positions}) for this account",
        )

    # Daily loss limit: realized P/L today vs equity * max_daily_loss_percent
    daily_limit = float(exec_settings.max_daily_loss_percent or 0)
    if daily_limit > 0:
        day_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        today_pnl = await db.scalar(
            select(func.coalesce(func.sum(Trade.profit_loss), 0))
            .select_from(Trade)
            .join(Order, Order.id == Trade.order_id)
            .where(Order.account_id == account.id, Trade.closed_at >= day_start)
        )
        acct = await broker.get_account_info(str(account.id))
        equity = float(acct["equity"]) if acct and acct.get("equity") else 0.0
        if equity <= 0:
            raise HTTPException(503, "Broker equity unavailable; cannot enforce the daily loss limit")
        if float(today_pnl) <= -(equity * daily_limit / 100.0):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Daily loss limit reached ({float(today_pnl):.2f} <= -{equity * daily_limit / 100:.2f})",
            )

    order = Order(
        user_id=user.id,
        account_id=account.id,
        prediction_id=body.prediction_id,
        instrument_id=body.instrument_id,
        side=body.side.upper(),
        volume=body.volume,
        order_type=body.order_type,
        status="pending",
    )
    db.add(order)
    await db.flush()
    order.idempotency_key = f"nexus-{order.id}"
    await db.commit()
    await db.refresh(order)

    # Reaching this point means: trading_enabled + account enabled +
    # execution_mode=automatic (risk_service rejects everything else).
    instrument = await db.get(Instrument, body.instrument_id)
    symbol = instrument.symbol if instrument else ""
    result = await execution_client.dispatch_market_order(
        symbol=symbol,
        side=order.side,
        volume=float(order.volume),
        sl=body.sl,
        tp=body.tp,
        platform=account.platform,
        account_id=str(account.id),
        order_id=str(order.id),
    )
    if result.ok:
        if account.platform == "mt4":
            order.status = "submitted"
            order.broker_order_reference = None
        else:
            order.status = "filled"
            order.broker_order_reference = result.broker_ref
            db.add(
                Trade(
                    order_id=order.id,
                    entry_price=result.price,
                    opened_at=datetime.now(timezone.utc),
                )
            )
    else:
        order.status = "rejected"
        order.error = result.error
    await db.commit()
    await db.refresh(order)
    return order


@router.post("/close/{order_id}")
async def close_position(
    order_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    order = await db.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise HTTPException(404, "Order not found")
    if order.status != "filled":
        raise HTTPException(409, f"Order is {order.status}, not an open position")

    account = await _get_owned_account(db, user, order.account_id)
    if not order.broker_order_reference:
        raise HTTPException(409, "Order has no broker position reference")
    try:
        await _account_adapter(account)
    except Exception as exc:
            raise HTTPException(503, f"{account.platform.upper()} account is unavailable: {exc}") from exc
    result = await execution_client.dispatch_close(
        order.broker_order_reference,
        platform=account.platform,
        account_id=str(account.id),
    )
    if not result.ok:
        raise HTTPException(502, f"Close rejected: {result.error}")

    trade = await db.scalar(select(Trade).where(Trade.order_id == order.id))
    if trade is not None:
        trade.exit_price = result.price
        trade.closed_at = datetime.now(timezone.utc)
        # profit_loss is filled by reconciliation from broker deal history —
        # contract-size/quote-currency conversion makes client-side math unreliable.
        # Also populate profit_amount and loss_amount for monetary-based metrics
        if trade.profit_loss is not None:
            if trade.profit_loss > 0:
                trade.profit_amount = trade.profit_loss
                trade.loss_amount = 0
            elif trade.profit_loss < 0:
                trade.profit_amount = 0
                trade.loss_amount = -trade.profit_loss
    order.status = "closed"
    await db.commit()
    return {
        "detail": "Position closed",
        "order_id": str(order_id),
        "ticket": order.broker_order_reference,
    }


@router.get("/orders", response_model=list[OrderOut])
async def list_orders(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.scalars(
        select(Order)
        .where(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .limit(200)
    )
    orders = list(result)
    inst_ids = {o.instrument_id for o in orders if o.instrument_id}
    symbols = {}
    if inst_ids:
        rows = await db.scalars(select(Instrument).where(Instrument.id.in_(inst_ids)))
        symbols = {i.id: i.symbol for i in rows}
    for o in orders:
        o.symbol = symbols.get(o.instrument_id)  # transient attr for OrderOut
    return orders


@router.post("/close-all")
async def close_all_positions(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Close every open position across the user's configured broker accounts."""
    accounts = list(
        await db.scalars(select(TradingAccount).where(TradingAccount.user_id == user.id))
    )
    results = []
    for account in accounts:
        try:
            adapter = await _account_adapter(account)
            account_positions = await adapter.get_positions(str(account.id))
        except Exception as exc:
            results.append({"account_id": str(account.id), "ok": False, "error": str(exc)})
            continue
        for position in account_positions:
            position_id = position.get("ticket") or position.get("id") or position.get("position_id")
            if position_id is None:
                results.append({"account_id": str(account.id), "ok": False, "error": "Position has no identifier"})
                continue
            result = await execution_client.dispatch_close(
                position_id, platform=account.platform, account_id=str(account.id)
            )
            results.append({
                "account_id": str(account.id),
                "platform": account.platform,
                "ticket": position_id,
                "symbol": position.get("symbol"),
                "ok": result.ok,
                "error": result.error,
            })
    return {"closed": results}


@router.post("/close-position/{ticket}")
async def close_broker_position(
    ticket: int,
    account_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = await _get_owned_account(db, user, account_id)
    try:
        await _account_adapter(account)
    except Exception as exc:
        raise HTTPException(503, f"{account.platform.upper()} account is unavailable: {exc}") from exc
    result = await execution_client.dispatch_close(
        ticket, platform=account.platform, account_id=str(account.id)
    )
    if not result.ok:
        raise HTTPException(502, f"Close rejected: {result.error}")
    return {"detail": "Position closed", "ticket": ticket}


def realized_pnl_shares(gross_profit: float, gross_loss: float) -> tuple[float | None, float | None]:
    """Calculate monetary-based P/L percentages.

    Args:
        gross_profit: Sum of all winning trade P/L (positive amounts)
        gross_loss: Absolute sum of all losing trade P/L

    Returns:
        Tuple of (profit_percentage, loss_percentage)
        Both sum to 100% (ignoring zero-trade edge cases)
    """
    total = gross_profit + gross_loss
    if total <= 0:
        return None, None
    return (
        round(gross_profit / total * 100.0, 1),
        round(gross_loss / total * 100.0, 1),
    )


@router.get("/summary")
async def account_summary(
    account_id: uuid.UUID | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Broker account snapshot and trade stats for one owned account."""
    if account_id is not None:
        account_row = await _get_owned_account(db, user, account_id)
    else:
        account_row = await db.scalar(
            select(TradingAccount).where(TradingAccount.user_id == user.id).limit(1)
        )
    account_id = account_row.id if account_row else None

    stats = {
        "closed_trades": 0,
        "wins": 0,
        "losses": 0,
        "win_rate": None,
        "gross_profit": 0.0,
        "gross_loss": 0.0,
        "win_profit_percent": None,
        "loss_percent": None,
        "total_pnl": 0.0,
        "today_pnl": 0.0,
    }
    if account_id:
        row = (
            await db.execute(
                select(
                    func.count(),
                    func.count().filter(Trade.profit_loss > 0),
                    func.count().filter(Trade.profit_loss < 0),
                    func.coalesce(func.sum(Trade.profit_loss), 0),
                    func.coalesce(
                        func.sum(case((Trade.profit_loss > 0, Trade.profit_loss), else_=0)),
                        0,
                    ),
                    func.coalesce(
                        func.sum(case((Trade.profit_loss < 0, -Trade.profit_loss), else_=0)),
                        0,
                    ),
                )
                .select_from(Trade)
                .join(Order, Order.id == Trade.order_id)
                .where(Order.account_id == account_id, Trade.profit_loss.is_not(None))
            )
        ).one()
        closed, wins, losses, pnl, gross_profit, gross_loss = row
        gross_profit = float(gross_profit or 0)
        gross_loss = float(gross_loss or 0)
        win_profit_percent, loss_percent = realized_pnl_shares(gross_profit, gross_loss)
        day_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        today_pnl = await db.scalar(
            select(func.coalesce(func.sum(Trade.profit_loss), 0))
            .select_from(Trade)
            .join(Order, Order.id == Trade.order_id)
            .where(Order.account_id == account_id, Trade.closed_at >= day_start)
        )
        stats = {
            "closed_trades": closed,
            "wins": wins,
            "losses": losses,
            "win_rate": round(wins / closed, 4) if closed else None,
            "gross_profit": round(gross_profit, 2),
            "gross_loss": round(gross_loss, 2),
            "win_profit_percent": win_profit_percent,
            "loss_percent": loss_percent,
            "total_pnl": round(float(pnl), 2),
            "today_pnl": round(float(today_pnl or 0), 2),
        }

    adapter = None
    broker = None
    if account_row is not None:
        try:
            adapter = await _account_adapter(account_row)
            broker = await adapter.get_account_info(str(account_row.id))
        except Exception:
            broker = None
    try:
        positions = await adapter.get_positions(str(account_row.id)) if adapter and account_row else []
    except Exception:
        positions = []
    floating = round(sum(float(p.get("profit", 0)) for p in positions), 2)

    # Broker-side deal history is platform-specific; normalized DB trades are universal.
    broker_stats = None
    return {
        "platform": account_row.platform if account_row else None,
        "account": broker,
        "floating_pnl": floating,
        "open_positions": len(positions),
        "stats": stats,
        "broker_stats": broker_stats,
        "bridge_reachable": broker is not None,
    }


@router.get("/positions")
async def positions(
    account_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    accounts = (
        [await _get_owned_account(db, user, account_id)]
        if account_id is not None
        else list(await db.scalars(select(TradingAccount).where(TradingAccount.user_id == user.id)))
    )
    rows = []
    for account in accounts:
        try:
            adapter = await _account_adapter(account)
            account_positions = await adapter.get_positions(str(account.id))
        except Exception:
            continue
        rows.extend(
            {
                **position,
                "account_id": str(account.id),
                "platform": account.platform,
                "account_reference": account.account_reference,
            }
            for position in account_positions
        )
    return {"positions": rows}


@router.post("/kill-switch")
async def kill_switch(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.scalars(
        select(ExecutionSetting).where(
            ExecutionSetting.account_id.in_(
                select(TradingAccount.id).where(TradingAccount.user_id == user.id)
            )
        )
    )
    for row in result:
        row.enabled = False
    await db.commit()
    return {"detail": "Automated trading disabled for all your accounts"}


# Global engine instance storage (in production, use proper dependency injection)
_active_engines: dict[str, "app.services.auto_trading_engine.AutoTradingEngine"] = {}


@router.post("/auto-trading/start")
async def start_auto_trading(
    account_id: uuid.UUID | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Start the automated trading engine for the user."""
    raise HTTPException(
        503,
        "The in-API auto-trading engine is disabled: it does not record orders, "
        "enforce position/daily-loss limits or size positions from broker specs. "
        "Automated trading runs through services/execution/signal_executor.",
    )
    from app.services.auto_trading_engine import AutoTradingEngine

    # Check if already running
    engine_key = str(user.id)
    if engine_key in _active_engines:
        return {"detail": "Auto trading engine is already running"}

    # Verify account exists and belongs to user
    if account_id:
        account = await _get_owned_account(db, user, account_id)
    else:
        account = await db.scalar(
            select(TradingAccount).where(TradingAccount.user_id == user.id).limit(1)
        )

    if account is None:
        raise HTTPException(404, "No trading account found")

    # Check execution settings
    exec_settings = await db.scalar(
        select(ExecutionSetting).where(ExecutionSetting.account_id == account.id)
    )
    if exec_settings is None or not exec_settings.enabled:
        raise HTTPException(
            400,
            "Automated trading is not enabled for this account. "
            "Enable it in execution settings first."
        )

    # Create and start engine
    engine = AutoTradingEngine(db)
    _active_engines[engine_key] = engine

    # Start in background
    asyncio.create_task(engine.start(str(user.id), str(account.id) if account_id else None))

    return {
        "detail": "Auto trading engine started",
        "account_id": str(account.id),
        "platform": account.platform,
    }


@router.post("/auto-trading/stop")
async def stop_auto_trading(
    user: User = Depends(get_current_user),
):
    """Stop the automated trading engine for the user."""
    engine_key = str(user.id)
    if engine_key not in _active_engines:
        return {"detail": "Auto trading engine is not running"}

    engine = _active_engines[engine_key]
    await engine.stop()
    del _active_engines[engine_key]

    return {"detail": "Auto trading engine stopped"}


@router.get("/auto-trading/status")
async def auto_trading_status(
    user: User = Depends(get_current_user),
):
    """Get the status of the automated trading engine."""
    engine_key = str(user.id)
    is_running = engine_key in _active_engines

    return {
        "running": is_running,
        "user_id": str(user.id),
    }
