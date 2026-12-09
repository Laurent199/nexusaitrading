import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_db
from app.models import User
from app.models.trading import ExecutionSetting, Order, RiskEvent, Trade, TradingAccount
from app.schemas.trading import (
    AccountConnect,
    AccountOut,
    ExecutionSettingsIn,
    ExecutionSettingsOut,
)

router = APIRouter()


async def _get_owned_account(db: AsyncSession, user: User, account_id: uuid.UUID) -> TradingAccount:
    account = await db.get(TradingAccount, account_id)
    if account is None or account.user_id != user.id:
        raise HTTPException(404, "Account not found")
    return account


@router.post("/connect", response_model=AccountOut, status_code=201)
async def connect_account(
    body: AccountConnect,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = TradingAccount(
        user_id=user.id,
        platform=body.platform.lower(),
        broker_name=body.broker_name,
        account_reference=body.account_reference,
        environment=body.environment,
        connection_status="pending",
    )
    db.add(account)
    await db.flush()
    db.add(ExecutionSetting(account_id=account.id))
    await db.commit()
    await db.refresh(account)
    return account


@router.get("", response_model=list[AccountOut])
async def list_accounts(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.scalars(select(TradingAccount).where(TradingAccount.user_id == user.id))
    return list(result)


@router.post("/{account_id}/verify")
async def verify_account(
    account_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Check the local MT5 bridge session matches this account's login."""
    from app.services import execution_client

    account = await _get_owned_account(db, user, account_id)
    info = await execution_client.mt5_bridge.get_account()
    if info is None:
        account.connection_status = "disconnected"
        await db.commit()
        raise HTTPException(503, "MT5 bridge unreachable — is the bridge running and MT5 logged in?")
    login = str(info.get("login") or "")
    ref = (account.account_reference or "").strip()
    if ref and login != ref:
        account.connection_status = "mismatch"
        await db.commit()
        raise HTTPException(
            409,
            f"Bridge is logged into account {login}, not {ref}. Log the MT5 terminal into the right account.",
        )
    account.connection_status = "connected"
    await db.commit()
    return {"status": "connected", "login": login, "server": info.get("server"),
            "balance": info.get("balance"), "equity": info.get("equity")}


@router.delete("/{account_id}", status_code=204)
async def disconnect_account(
    account_id: uuid.UUID,
    force: bool = False,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = await _get_owned_account(db, user, account_id)
    order_count = await db.scalar(
        select(func.count()).select_from(Order).where(Order.account_id == account_id)
    )
    if order_count and not force:
        raise HTTPException(
            409,
            f"Account has {order_count} order(s) — pass ?force=true to also delete its order/trade history",
        )
    if order_count:
        # Force removal: delete dependent rows first (orders -> trades).
        order_ids = select(Order.id).where(Order.account_id == account_id)
        await db.execute(delete(Trade).where(Trade.order_id.in_(order_ids)))
        await db.execute(delete(Order).where(Order.account_id == account_id))
    await db.execute(
        delete(ExecutionSetting).where(ExecutionSetting.account_id == account_id)
    )
    await db.execute(
        update(RiskEvent).where(RiskEvent.account_id == account_id).values(account_id=None)
    )
    await db.flush()
    await db.delete(account)
    await db.commit()


@router.get("/settings/{account_id}", response_model=ExecutionSettingsOut)
async def get_settings(
    account_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_owned_account(db, user, account_id)
    row = await db.scalar(select(ExecutionSetting).where(ExecutionSetting.account_id == account_id))
    if row is None:
        raise HTTPException(404, "Settings not found")
    return row


@router.patch("/settings/{account_id}", response_model=ExecutionSettingsOut)
async def update_settings(
    account_id: uuid.UUID,
    body: ExecutionSettingsIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_owned_account(db, user, account_id)
    row = await db.scalar(select(ExecutionSetting).where(ExecutionSetting.account_id == account_id))
    if row is None:
        row = ExecutionSetting(account_id=account_id)
        db.add(row)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    await db.commit()
    await db.refresh(row)
    return row
