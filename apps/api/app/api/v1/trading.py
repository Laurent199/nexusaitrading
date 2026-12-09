import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_db
from app.models import User
from app.models.trading import ExecutionSetting, Order, TradingAccount
from app.schemas.trading import OrderOut, OrderRequest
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
    try:
        check_order_request(exec_settings)
    except RiskRejection as e:
        raise HTTPException(status.HTTP_403_FORBIDDEN, e.reason)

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
    await db.commit()
    await db.refresh(order)
    # Dispatch to the execution gateway / MT bridge happens in Sprint 5.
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
    # Position close dispatch lands with the execution gateway.
    return {"detail": "Close request recorded", "order_id": str(order_id)}


@router.get("/orders", response_model=list[OrderOut])
async def list_orders(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.scalars(
        select(Order)
        .where(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .limit(200)
    )
    return list(result)


@router.get("/positions")
async def positions(user: User = Depends(get_current_user)):
    # Open positions come from the broker via the execution gateway (Sprint 5).
    return {"positions": []}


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
