import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_db
from app.models import User
from app.models.trading import ExecutionSetting, Order, RiskEvent, Trade, TradingAccount
from app.security.broker_credentials import decrypt_credentials, encrypt_credentials
from app.services import execution_client
from app.schemas.trading import (
    AccountConnect,
    AccountOut,
    BridgeEndpointUpdate,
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
    # Hosted fleet slots cost real infrastructure per account: live trading
    # environments only. Demo users must run the self-hosted agent instead.
    if body.hosting_mode == "hosted" and body.environment != "live":
        raise HTTPException(
            422,
            "NEXUS Cloud VPS is available for live trading accounts only — "
            "for demo accounts, use the self-hosted agent on your own PC/VPS",
        )
    try:
        encrypted_credentials = encrypt_credentials(body.credentials)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    # Plan limit: cap live-environment accounts per subscription tier.
    if body.environment == "live":
        from app.models.billing import SubscriptionPlan
        from app.services import billing_service

        sub = await billing_service.get_subscription(db, user.id)
        plan = await db.get(SubscriptionPlan, sub["plan_slug"] or "starter")
        live_count = await db.scalar(
            select(func.count()).select_from(TradingAccount).where(
                TradingAccount.user_id == user.id,
                TradingAccount.environment == "live",
            )
        )
        limit = plan.live_accounts if plan else 1
        if limit >= 0 and (live_count or 0) >= limit:
            raise HTTPException(
                402,
                f"Your {sub['plan_slug']} plan allows {limit} live account(s) — upgrade at /pricing",
            )
    account = TradingAccount(
        user_id=user.id,
        platform=body.platform,
        broker_name=body.broker_name,
        account_reference=body.account_reference,
        environment=body.environment,
        hosting_mode=body.hosting_mode,
        provisioning_status="requested" if body.hosting_mode == "hosted" else "not_requested",
        broker_credentials_encrypted=encrypted_credentials,
        connection_status="pending",
    )
    db.add(account)
    await db.flush()
    db.add(ExecutionSetting(account_id=account.id))
    await db.commit()
    await db.refresh(account)
    return account


@router.get("/agent-config")
async def agent_config(request: Request, user: User = Depends(get_current_user)):
    """Prefilled agent.json for the NEXUS MT5 Agent one-click setup.
    The agent still prompts for passwords locally — they are never sent here."""
    base = str(request.base_url).rstrip("/")
    return {
        "nexus_api": f"{base}/api/v1",
        "nexus_email": user.email,
        "nexus_password": "",
        "mt5_login": "",
        "mt5_password": "",
        "mt5_server": "",
        "mt5_path": r"C:\Program Files\MetaTrader 5\terminal64.exe",
        "local_port": 18765,
        "environment": "demo",
        "bridge_token": "",
    }


@router.get("", response_model=list[AccountOut])
async def list_accounts(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.scalars(select(TradingAccount).where(TradingAccount.user_id == user.id))
    return list(result)


@router.post("/{account_id}/verify")
async def verify_account(
    account_id: uuid.UUID,
    adopt: bool = False,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Connect/verify this account using its registered platform adapter."""
    account = await _get_owned_account(db, user, account_id)
    try:
        credentials = decrypt_credentials(account.broker_credentials_encrypted)
        if adopt:
            # Skip the login/server match so the adapter returns whatever
            # account the terminal is actually logged into.
            credentials.pop("account_number", None)
            credentials.pop("server", None)
        if account.account_reference and not adopt:
            credentials.setdefault("account_number", account.account_reference)
        credentials.setdefault(
            "environment", "live" if account.environment == "live" else "practice"
        )
        adapter = execution_client.bridge_service.for_platform(account.platform)
        info = await adapter.connect(str(account.id), credentials)
    except Exception as exc:
        account.connection_status = "disconnected"
        await db.commit()
        raise HTTPException(503, f"{account.platform.upper()} bridge unavailable: {exc}") from exc
    if info is None:
        account.connection_status = "disconnected"
        await db.commit()
        raise HTTPException(503, f"{account.platform.upper()} bridge returned no account information")
    login = str(info.get("login") or info.get("account_id") or "")
    ref = (account.account_reference or "").strip()
    if ref and login != ref:
        if adopt:
            # User confirmed: the terminal's actual login becomes the reference.
            account.account_reference = login
            account.connection_status = "connected"
            await db.commit()
            return {
                "status": "connected",
                "platform": account.platform,
                "login": login,
                "server": info.get("server"),
                "balance": info.get("balance"),
                "equity": info.get("equity"),
                "adopted": True,
            }
        account.connection_status = "mismatch"
        await db.commit()
        raise HTTPException(
            409,
            f"{account.platform.upper()} terminal is logged into account {login}, not {ref}. "
            f"Log into the correct {account.platform.upper()} account, or reconnect to adopt this one.",
        )
    account.connection_status = "connected"
    await db.commit()
    return {
        "status": "connected",
        "platform": account.platform,
        "login": login,
        "server": info.get("server"),
        "balance": info.get("balance"),
        "equity": info.get("equity"),
    }


@router.put("/{account_id}/bridge", response_model=AccountOut)
async def update_bridge_endpoint(
    account_id: uuid.UUID,
    body: BridgeEndpointUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Register/update the bridge endpoint for an account (used by bridge agents)."""
    account = await _get_owned_account(db, user, account_id)
    credentials = decrypt_credentials(account.broker_credentials_encrypted)
    credentials["bridge_url"] = body.bridge_url.rstrip("/")
    if body.bridge_token:
        credentials["bridge_token"] = body.bridge_token
    try:
        account.broker_credentials_encrypted = encrypt_credentials(credentials)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    account.connection_status = "pending"
    await db.commit()
    await db.refresh(account)
    return account


@router.delete("/{account_id}", status_code=204)
async def disconnect_account(
    account_id: uuid.UUID,
    force: bool = False,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = await _get_owned_account(db, user, account_id)
    try:
        adapter = execution_client.bridge_service.for_platform(account.platform)
        await adapter.disconnect(str(account.id))
    except execution_client.BrokerNotConfigured:
        pass
    except Exception as exc:
        raise HTTPException(502, f"Could not disconnect {account.platform.upper()}: {exc}") from exc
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
