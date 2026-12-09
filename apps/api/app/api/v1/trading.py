import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_db
from app.models import Instrument, User
from app.models.trading import ExecutionSetting, Order, Trade, TradingAccount
from app.schemas.trading import OrderOut, OrderRequest
from app.services import execution_client
from app.services.risk_service import RiskRejection, check_order_request

router = APIRouter()


async def _get_owned_account(db: AsyncSession, user: User, account_id: uuid.UUID) -> TradingAccount:
    account = await db.get(TradingAccount, account_id)
    if account is None or account.user_id != user.id:
        raise HTTPException(404, "Account not found")
    return account


@router.post("/execute", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
async def execute_order(
    body: OrderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = await _get_owned_account(db, user, body.account_id)
    exec_settings = await db.scalar(
        select(ExecutionSetting).where(ExecutionSetting.account_id == account.id)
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
        acct = await execution_client.mt5_bridge.get_account()
        equity = float(acct["equity"]) if acct and acct.get("equity") else 0.0
        if equity > 0 and float(today_pnl) <= -(equity * daily_limit / 100.0):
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
    )
    if result.ok:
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

    instrument = await db.get(Instrument, order.instrument_id)
    symbol = (instrument.symbol if instrument else "").replace("/", "")
    positions = await execution_client.mt5_bridge.get_positions()
    match = next(
        (p for p in positions if p["symbol"].upper() == symbol.upper() and p["type"] == order.side),
        None,
    )
    if match is None:
        raise HTTPException(404, "No open broker position matches this order")
    result = await execution_client.dispatch_close(match["ticket"])
    if not result.ok:
        raise HTTPException(502, f"Close rejected: {result.error}")

    trade = await db.scalar(select(Trade).where(Trade.order_id == order.id))
    if trade is not None:
        trade.exit_price = result.price
        trade.closed_at = datetime.now(timezone.utc)
        # profit_loss is filled by reconciliation from broker deal history —
        # contract-size/quote-currency conversion makes client-side math unreliable.
    order.status = "closed"
    await db.commit()
    return {"detail": "Position closed", "order_id": str(order_id), "ticket": match["ticket"]}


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
async def close_all_positions(user: User = Depends(get_current_user)):
    """Close every open broker position (panic / end-of-session control)."""
    positions = await execution_client.mt5_bridge.get_positions()
    results = []
    for p in positions:
        r = await execution_client.dispatch_close(p["ticket"])
        results.append({"ticket": p["ticket"], "symbol": p["symbol"], "ok": r.ok})
    return {"closed": results}


@router.post("/close-position/{ticket}")
async def close_broker_position(
    ticket: int,
    user: User = Depends(get_current_user),
):
    result = await execution_client.dispatch_close(ticket)
    if not result.ok:
        raise HTTPException(502, f"Close rejected: {result.error}")
    return {"detail": "Position closed", "ticket": ticket}


@router.get("/positions")
async def positions(user: User = Depends(get_current_user)):
    try:
        rows = await execution_client.mt5_bridge.get_positions()
    except Exception:
        rows = []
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
