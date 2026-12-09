import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_db
from app.models import User
from app.models.trading import ExecutionSetting, TradingAccount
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


@router.delete("/{account_id}", status_code=204)
async def disconnect_account(
    account_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = await _get_owned_account(db, user, account_id)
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
