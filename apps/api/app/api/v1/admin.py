import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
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


# --------------------------------------------------------- payment addresses


class PaymentAddressIn(BaseModel):
    currency: str = Field(min_length=2, max_length=10)
    network: str = Field(min_length=2, max_length=20)
    address: str = Field(min_length=8, max_length=160)
    label: str | None = Field(default=None, max_length=80)
    enabled: bool = True
    sort_order: int = 0


class PaymentAddressPatch(BaseModel):
    currency: str | None = Field(default=None, min_length=2, max_length=10)
    network: str | None = Field(default=None, min_length=2, max_length=20)
    address: str | None = Field(default=None, min_length=8, max_length=160)
    label: str | None = Field(default=None, max_length=80)
    enabled: bool | None = None
    sort_order: int | None = None


def _addr_out(a) -> dict:
    return {
        "id": str(a.id),
        "currency": a.currency,
        "network": a.network,
        "address": a.address,
        "label": a.label,
        "enabled": a.enabled,
        "sort_order": a.sort_order,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


@router.get("/payment-addresses")
async def list_payment_addresses(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_admin(user)
    from app.models.billing import PaymentAddress

    rows = await db.scalars(select(PaymentAddress).order_by(PaymentAddress.sort_order, PaymentAddress.created_at))
    return [_addr_out(a) for a in rows]


@router.post("/payment-addresses", status_code=201)
async def create_payment_address(
    body: PaymentAddressIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(user)
    from app.models.billing import PaymentAddress

    addr = PaymentAddress(
        currency=body.currency.strip().lower(),
        network=body.network.strip().lower(),
        address=body.address.strip(),
        label=body.label,
        enabled=body.enabled,
        sort_order=body.sort_order,
    )
    db.add(addr)
    await _audit(db, user, "admin.payment_address.create",
                 {"currency": addr.currency, "network": addr.network})
    await db.commit()
    await db.refresh(addr)
    return _addr_out(addr)


@router.patch("/payment-addresses/{address_id}")
async def update_payment_address(
    address_id: uuid.UUID,
    body: PaymentAddressPatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(user)
    from app.models.billing import PaymentAddress

    addr = await db.get(PaymentAddress, address_id)
    if addr is None:
        raise HTTPException(404, "Payment address not found")
    for field, value in body.model_dump(exclude_unset=True).items():
        if isinstance(value, str):
            value = value.strip().lower() if field in ("currency", "network") else value.strip()
        setattr(addr, field, value)
    await _audit(db, user, "admin.payment_address.update", {"id": str(addr.id)})
    await db.commit()
    await db.refresh(addr)
    return _addr_out(addr)


@router.delete("/payment-addresses/{address_id}", status_code=204)
async def delete_payment_address(
    address_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(user)
    from app.models.billing import PaymentAddress

    addr = await db.get(PaymentAddress, address_id)
    if addr is None:
        raise HTTPException(404, "Payment address not found")
    await _audit(db, user, "admin.payment_address.delete",
                 {"currency": addr.currency, "network": addr.network})
    await db.delete(addr)
    await db.commit()


# --------------------------------------------------------------- payments


class PaymentConfirmIn(BaseModel):
    tx_hash: str | None = Field(default=None, max_length=120)


@router.get("/payments")
async def list_payments(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(100, ge=1, le=500),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(user)
    from app.models.billing import Partner, Payment

    q = (
        select(Payment, User.email, Partner.code)
        .join(User, User.id == Payment.user_id)
        .outerjoin(Partner, Partner.id == Payment.partner_id)
        .order_by(Payment.created_at.desc())
        .limit(limit)
    )
    if status_filter:
        q = q.where(Payment.status == status_filter)
    rows = (await db.execute(q)).all()
    return [
        {
            "id": str(p.id),
            "user_id": str(p.user_id),
            "user_email": email,
            "partner_code": partner_code,
            "plan_slug": p.plan_slug,
            "billing_cycle": p.billing_cycle,
            "amount_usd": float(p.amount_usd),
            "currency": p.pay_currency,
            "network": p.network,
            "method": p.method,
            "pay_address": p.pay_address,
            "tx_hash": p.tx_hash,
            "status": p.status,
            "order_id": p.order_id,
            "created_at": p.created_at.isoformat() if p.created_at else None,
            "paid_at": p.paid_at.isoformat() if p.paid_at else None,
        }
        for p, email, partner_code in rows
    ]


@router.post("/payments/{payment_id}/confirm")
async def confirm_payment(
    payment_id: uuid.UUID,
    body: PaymentConfirmIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Manually confirm a direct-transfer payment after verifying on-chain."""
    _require_admin(user)
    from app.models.billing import Payment
    from app.services import billing_service

    payment = await db.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(404, "Payment not found")
    if payment.status == "finished":
        return {"status": "already_activated"}
    if payment.method != "manual":
        raise HTTPException(400, "Only manual payments can be confirmed here")
    await billing_service.activate_payment(db, payment, body.tx_hash)
    await _audit(db, user, "admin.payment.confirm",
                 {"payment": str(payment.id), "order": payment.order_id,
                  "tx_hash": body.tx_hash})

    from app.websocket.manager import manager

    await manager.publish(
        "notifications",
        {
            "type": "subscription_activated",
            "user_id": str(payment.user_id),
            "plan": payment.plan_slug,
        },
    )
    await billing_service.send_activation_email(db, payment.user_id, payment.plan_slug)
    return {"status": "activated"}


@router.post("/payments/{payment_id}/reject")
async def reject_payment(
    payment_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(user)
    from app.models.billing import Payment

    payment = await db.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(404, "Payment not found")
    if payment.status != "pending":
        raise HTTPException(409, f"Payment is {payment.status}")
    payment.status = "failed"
    await _audit(db, user, "admin.payment.reject", {"payment": str(payment.id)})
    await db.commit()
    return {"status": "rejected"}


# ---------------------------------------------------------------- partners


class PartnerIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=2, max_length=40)
    contact_email: str | None = Field(default=None, max_length=255)
    commission_pct: float = Field(default=25.0, ge=0, le=100)
    status: str = Field(default="active", pattern="^(active|paused|disabled)$")
    notes: str | None = None


class PartnerPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    code: str | None = Field(default=None, min_length=2, max_length=40)
    contact_email: str | None = Field(default=None, max_length=255)
    commission_pct: float | None = Field(default=None, ge=0, le=100)
    status: str | None = Field(default=None, pattern="^(active|paused|disabled)$")
    notes: str | None = None


def _partner_out(p) -> dict:
    return {
        "id": str(p.id),
        "name": p.name,
        "code": p.code,
        "contact_email": p.contact_email,
        "commission_pct": float(p.commission_pct),
        "status": p.status,
        "notes": p.notes,
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }


@router.get("/partners")
async def list_partners(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_admin(user)
    from app.models.billing import Partner

    rows = await db.scalars(select(Partner).order_by(Partner.created_at.desc()))
    return [_partner_out(p) for p in rows]


@router.post("/partners", status_code=201)
async def create_partner(
    body: PartnerIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(user)
    from app.models.billing import Partner

    code = body.code.strip().lower()
    if await db.scalar(select(Partner).where(Partner.code == code)):
        raise HTTPException(409, "Partner code already exists")
    partner = Partner(
        name=body.name.strip(),
        code=code,
        contact_email=body.contact_email,
        commission_pct=body.commission_pct,
        status=body.status,
        notes=body.notes,
    )
    db.add(partner)
    await _audit(db, user, "admin.partner.create", {"code": code, "name": partner.name})
    await db.commit()
    await db.refresh(partner)
    return _partner_out(partner)


@router.patch("/partners/{partner_id}")
async def update_partner(
    partner_id: uuid.UUID,
    body: PartnerPatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(user)
    from app.models.billing import Partner

    partner = await db.get(Partner, partner_id)
    if partner is None:
        raise HTTPException(404, "Partner not found")
    data = body.model_dump(exclude_unset=True)
    if "code" in data and data["code"]:
        data["code"] = data["code"].strip().lower()
        clash = await db.scalar(
            select(Partner).where(Partner.code == data["code"], Partner.id != partner.id)
        )
        if clash:
            raise HTTPException(409, "Partner code already exists")
    for field, value in data.items():
        if isinstance(value, str):
            value = value.strip()
        setattr(partner, field, value)
    await _audit(db, user, "admin.partner.update", {"id": str(partner.id)})
    await db.commit()
    await db.refresh(partner)
    return _partner_out(partner)


@router.delete("/partners/{partner_id}", status_code=204)
async def delete_partner(
    partner_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(user)
    from app.models.billing import Partner

    partner = await db.get(Partner, partner_id)
    if partner is None:
        raise HTTPException(404, "Partner not found")
    await _audit(db, user, "admin.partner.delete", {"code": partner.code})
    await db.delete(partner)
    await db.commit()


@router.get("/partners/{partner_id}/report")
async def partner_report(
    partner_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Commission report: counts + gross revenue from finished payments only."""
    _require_admin(user)
    from app.models.billing import Partner, Payment

    partner = await db.get(Partner, partner_id)
    if partner is None:
        raise HTTPException(404, "Partner not found")

    rows = (
        await db.execute(
            select(Payment)
            .where(Payment.partner_id == partner.id)
            .order_by(Payment.created_at.desc())
            .limit(500)
        )
    ).scalars().all()

    finished = [p for p in rows if p.status == "finished"]
    gross = sum(float(p.amount_usd) for p in finished)
    pending = sum(float(p.amount_usd) for p in rows if p.status == "pending")
    pct = float(partner.commission_pct)
    return {
        "partner": _partner_out(partner),
        "payments_count": len(rows),
        "finished_count": len(finished),
        "gross_usd": round(gross, 2),
        "pending_usd": round(pending, 2),
        "commission_pct": pct,
        "commission_owed_usd": round(gross * pct / 100, 2),
        "referral_url": f"/pricing?ref={partner.code}",
        "payments": [
            {
                "order_id": p.order_id,
                "plan_slug": p.plan_slug,
                "amount_usd": float(p.amount_usd),
                "status": p.status,
                "method": p.method,
                "created_at": p.created_at.isoformat() if p.created_at else None,
                "paid_at": p.paid_at.isoformat() if p.paid_at else None,
            }
            for p in rows[:100]
        ],
    }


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
