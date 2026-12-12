import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.dependencies import get_current_user, get_db
from app.models import User
from app.models.ai import AiModel, Prediction
from app.models.market import DataSource, Instrument, MarketCandle
from app.models.trading import (
    AuditLog,
    ExecutionSetting,
    Order,
    Trade,
    TradingAccount,
)
from app.schemas.admin import (
    AdminAccountOut,
    AdminUserOut,
    AdminUserUpdate,
    AuditLogOut,
    DataSourceOut,
    InstrumentIn,
    InstrumentOut,
    ModelStatusIn,
    ToggleIn,
)
from app.services import execution_client

router = APIRouter()
settings = get_settings()


def _require_admin(user: User):
    if user.role != "admin":
        raise HTTPException(403, "Admin only")


async def _audit(db: AsyncSession, user: User, action: str, details: dict | None = None):
    db.add(AuditLog(user_id=user.id, action=action, details=details or {}))


# ---------------------------------------------------------------- overview


@router.get("/overview")
async def overview(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_admin(user)
    instruments = (await db.scalars(select(Instrument))).all()
    sources = (await db.scalars(select(DataSource))).all()
    models = (await db.scalars(select(AiModel))).all()
    users = await db.scalar(select(func.count()).select_from(User))
    orders = await db.scalar(select(func.count()).select_from(Order))
    trades = await db.scalar(select(func.count()).select_from(Trade))
    return {
        "users": users,
        "orders": orders,
        "trades": trades,
        "instruments": len(instruments),
        "instruments_enabled": sum(1 for i in instruments if i.enabled),
        "data_sources": [
            {"name": s.name, "type": s.provider_type, "enabled": s.enabled} for s in sources
        ],
        "ai_models": [
            {"name": m.model_name, "version": m.version, "status": m.status} for m in models
        ],
        "models_by_status": {
            "testing": sum(1 for m in models if m.status == "testing"),
            "active": sum(1 for m in models if m.status == "active"),
            "retired": sum(1 for m in models if m.status == "retired"),
        },
    }


@router.get("/system")
async def system_status(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Live health of every subsystem the admin cares about."""
    _require_admin(user)

    bridge = await execution_client.mt5_bridge.get_account()

    latest_candle = await db.scalar(select(func.max(MarketCandle.open_time)))
    candle_age_seconds = None
    if latest_candle is not None:
        if latest_candle.tzinfo is None:
            latest_candle = latest_candle.replace(tzinfo=timezone.utc)
        candle_age_seconds = int((datetime.now(timezone.utc) - latest_candle).total_seconds())

    open_orders = await db.scalar(
        select(func.count()).select_from(Order).where(Order.status == "filled")
    )
    automation_accounts = await db.scalar(
        select(func.count()).select_from(ExecutionSetting).where(ExecutionSetting.enabled.is_(True))
    )
    active_predictions = await db.scalar(
        select(func.count()).select_from(Prediction).where(Prediction.status == "active")
    )

    return {
        "api": {"env": settings.api_env, "trading_enabled": settings.trading_enabled,
                "execution_mode": settings.execution_mode},
        "bridge": {
            "reachable": bridge is not None,
            "account": bridge,
        },
        "database": {"latest_candle_age_seconds": candle_age_seconds},
        "trading": {
            "open_positions_in_db": open_orders,
            "automation_accounts_enabled": automation_accounts,
            "active_predictions": active_predictions,
        },
    }


# ------------------------------------------------------------------- users


@router.get("/users", response_model=list[AdminUserOut])
async def list_users(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_admin(user)
    result = await db.scalars(select(User).order_by(User.created_at.desc()))
    return list(result)


@router.patch("/users/{user_id}", response_model=AdminUserOut)
async def update_user(
    user_id: uuid.UUID,
    body: AdminUserUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(user)
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(404, "User not found")

    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(400, "Nothing to update")

    # Guard: an admin cannot lock themselves out of the panel.
    if target.id == user.id and (
        changes.get("role") == "user" or changes.get("status") == "suspended"
    ):
        raise HTTPException(400, "You cannot demote or suspend your own admin account")

    for field, value in changes.items():
        setattr(target, field, value)
    await _audit(db, user, "admin.user.update", {"target": str(target.id), **changes})
    await db.commit()
    await db.refresh(target)
    return target


@router.delete("/users/{user_id}", status_code=204)
async def delete_user(
    user_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(user)
    if user_id == user.id:
        raise HTTPException(400, "You cannot delete your own account")
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(404, "User not found")

    has_orders = await db.scalar(
        select(func.count()).select_from(Order).where(Order.user_id == user_id)
    )
    if has_orders:
        raise HTTPException(
            409, "User has order history — suspend the account instead of deleting it"
        )
    await _audit(db, user, "admin.user.delete", {"target": str(target.id), "email": target.email})
    await db.delete(target)
    await db.commit()


# ------------------------------------------------------------------ models


@router.get("/models")
async def list_models(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_admin(user)
    result = await db.scalars(select(AiModel).order_by(AiModel.created_at.desc()))
    return [
        {
            "id": str(m.id),
            "name": m.model_name,
            "version": m.version,
            "status": m.status,
            "artifact_uri": m.artifact_uri,
            "metadata": m.metadata_,
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m in result
    ]


async def _set_model_status(
    model_id: str, status: str, user: User, db: AsyncSession
):
    model = await db.get(AiModel, uuid.UUID(model_id))
    if model is None:
        raise HTTPException(404, "Model not found")
    old = model.status
    model.status = status
    await _audit(db, user, "admin.model.status", {"model": model.model_name,
                                                "version": model.version,
                                                "from": old, "to": status})
    await db.commit()
    return {"id": model_id, "status": status}


@router.post("/models/{model_id}/status")
async def set_model_status(
    model_id: str,
    body: ModelStatusIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Set a model's lifecycle status: testing | active | retired.
    Only 'active' models may feed automated execution."""
    _require_admin(user)
    return await _set_model_status(model_id, body.status, user, db)


@router.post("/models/{model_id}/promote")
async def promote_model(model_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Legacy alias for status=active."""
    _require_admin(user)
    return await _set_model_status(model_id, "active", user, db)


# ----------------------------------------------------------- market data


@router.get("/data-sources", response_model=list[DataSourceOut])
async def list_data_sources(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_admin(user)
    result = await db.scalars(select(DataSource).order_by(DataSource.name))
    return list(result)


@router.patch("/data-sources/{source_id}", response_model=DataSourceOut)
async def update_data_source(
    source_id: uuid.UUID,
    body: ToggleIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(user)
    source = await db.get(DataSource, source_id)
    if source is None:
        raise HTTPException(404, "Data source not found")
    source.enabled = body.enabled
    await _audit(db, user, "admin.datasource.toggle",
                 {"source": source.name, "enabled": body.enabled})
    await db.commit()
    await db.refresh(source)
    return source


@router.get("/instruments", response_model=list[InstrumentOut])
async def list_instruments_admin(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_admin(user)
    result = await db.scalars(select(Instrument).order_by(Instrument.symbol))
    return list(result)


@router.post("/instruments", response_model=InstrumentOut, status_code=201)
async def create_instrument(
    body: InstrumentIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(user)
    symbol = body.symbol.upper().strip()
    if "/" not in symbol:
        symbol = f"{symbol[:3]}/{symbol[3:]}" if len(symbol) == 6 else symbol
    existing = await db.scalar(select(Instrument).where(Instrument.symbol == symbol))
    if existing:
        raise HTTPException(409, "Instrument already exists")
    inst = Instrument(
        symbol=symbol,
        base_currency=body.base_currency or symbol.split("/")[0],
        quote_currency=body.quote_currency or (symbol.split("/")[1] if "/" in symbol else None),
        category=body.category,
        enabled=True,
    )
    db.add(inst)
    await _audit(db, user, "admin.instrument.create", {"symbol": symbol})
    await db.commit()
    await db.refresh(inst)
    return inst


@router.patch("/instruments/{instrument_id}", response_model=InstrumentOut)
async def update_instrument(
    instrument_id: uuid.UUID,
    body: ToggleIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(user)
    inst = await db.get(Instrument, instrument_id)
    if inst is None:
        raise HTTPException(404, "Instrument not found")
    inst.enabled = body.enabled
    await _audit(db, user, "admin.instrument.toggle",
                 {"symbol": inst.symbol, "enabled": body.enabled})
    await db.commit()
    await db.refresh(inst)
    return inst


# ------------------------------------------------------------- trading ops


@router.get("/trading/accounts", response_model=list[AdminAccountOut])
async def list_trading_accounts(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Every user's trading accounts + automation settings (admin view)."""
    _require_admin(user)
    rows = (
        await db.execute(
            select(TradingAccount, User.email, ExecutionSetting)
            .join(User, User.id == TradingAccount.user_id)
            .outerjoin(ExecutionSetting, ExecutionSetting.account_id == TradingAccount.id)
            .order_by(TradingAccount.created_at.desc())
        )
    ).all()
    return [
        AdminAccountOut(
            id=acc.id,
            user_id=acc.user_id,
            user_email=email,
            platform=acc.platform,
            environment=acc.environment,
            connection_status=acc.connection_status,
            automation_enabled=bool(es.enabled) if es else False,
            max_open_positions=es.max_open_positions if es else None,
            created_at=acc.created_at,
        )
        for acc, email, es in rows
    ]


@router.post("/trading/kill-switch")
async def global_kill_switch(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Disable automation on EVERY trading account across all users."""
    _require_admin(user)
    result = await db.scalars(select(ExecutionSetting).where(ExecutionSetting.enabled.is_(True)))
    count = 0
    for row in result:
        row.enabled = False
        count += 1
    await _audit(db, user, "admin.trading.kill_switch", {"accounts_disabled": count})
    await db.commit()
    return {"detail": "Automation disabled on all accounts", "accounts_disabled": count}


# --------------------------------------------------------------- audit log


@router.get("/audit-logs", response_model=list[AuditLogOut])
async def list_audit_logs(
    limit: int = Query(100, ge=1, le=500),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(user)
    rows = (
        await db.execute(
            select(AuditLog, User.email)
            .outerjoin(User, User.id == AuditLog.user_id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        )
    ).all()
    return [
        AuditLogOut(
            id=log.id,
            user_id=log.user_id,
            user_email=email,
            action=log.action,
            details=log.details or {},
            created_at=log.created_at,
        )
        for log, email in rows
    ]
