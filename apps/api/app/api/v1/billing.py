import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_db
from app.models import Payment, User
from app.services import billing_service

log = logging.getLogger("nexus.billing")

router = APIRouter()
webhook_router = APIRouter()


class CheckoutIn(BaseModel):
    plan_slug: str = Field(min_length=1, max_length=30)
    cycle: str = Field(default="month", pattern="^(month|year)$")
    units: int = Field(default=0, ge=0, le=billing_service.TOPUP_MAX_UNITS)
    method: str = Field(default="auto", pattern="^(auto|nowpayments|manual)$")
    address_id: str | None = None
    partner_code: str | None = Field(default=None, max_length=40)


class TopupIn(BaseModel):
    units: int = Field(ge=1, le=billing_service.TOPUP_MAX_UNITS)


@router.get("/plans")
async def plans(db: AsyncSession = Depends(get_db)):
    rows = await billing_service.list_plans(db)
    addresses = await billing_service.list_payment_addresses(db)
    return {
        "plans": [billing_service.plan_public(p) for p in rows],
        "payment_addresses": [billing_service.address_public(a) for a in addresses],
        "topup": {
            "unit_price_usd": billing_service.TOPUP_UNIT_PRICE_USD,
            "max_units": billing_service.TOPUP_MAX_UNITS,
            "currency": billing_service.USDT_TRCE20,
            "network_warning": billing_service.TRON_WARN,
        },
        "configured": billing_service.api_configured(),
        "provider": billing_service.payment_provider(),
    }


@router.get("/partner/{code}")
async def partner_lookup(code: str, db: AsyncSession = Depends(get_db)):
    """Public referral lookup — returns partner display name for ?ref= links."""
    partner = await billing_service.resolve_partner(db, code)
    if partner is None:
        raise HTTPException(404, "Unknown partner code")
    return {"name": partner.name, "code": partner.code}


@router.get("/subscription")
async def subscription(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await billing_service.get_subscription(db, user.id)


@router.get("/payments")
async def my_payments(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    from sqlalchemy import desc

    rows = await db.scalars(
        select(Payment)
        .where(Payment.user_id == user.id)
        .order_by(desc(Payment.created_at))
        .limit(20)
    )
    return [
        {
            "order_id": p.order_id,
            "plan_slug": p.plan_slug,
            "amount_usd": float(p.amount_usd),
            "currency": p.pay_currency,
            "network": p.network,
            "status": p.status,
            "method": p.method,
            "created_at": p.created_at.isoformat() if p.created_at else None,
            "paid_at": p.paid_at.isoformat() if p.paid_at else None,
        }
        for p in rows
    ]


@router.post("/checkout")
async def checkout(
    body: CheckoutIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if billing_service.checkout_rate_limited(str(user.id)):
        raise HTTPException(429, "Too many checkout attempts — try again later")

    # Manual rail: pay directly to an admin-managed address.
    if body.method == "manual":
        if not body.address_id:
            raise HTTPException(400, "address_id is required for manual payment")
        try:
            return await billing_service.create_manual_checkout(
                db, user, body.plan_slug, body.cycle, body.units, body.address_id,
                partner_code=body.partner_code,
            )
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    if body.method == "nowpayments" or not billing_service.api_configured():
        if not billing_service.api_configured():
            raise HTTPException(503, "Crypto gateway is not configured — use a direct address")
    try:
        return await billing_service.create_checkout(
            db, user, body.plan_slug, body.cycle, body.units,
            partner_code=body.partner_code,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except RuntimeError as e:
        raise HTTPException(502, str(e)) from e


@webhook_router.post("/crypto-payment")
async def crypto_payment_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    """NOWPayments IPN. Only trust this endpoint when the HMAC signature verifies."""
    body = await request.body()
    signature = request.headers.get("x-nowpayments-sig")
    if not billing_service.verify_ipn_signature(body, signature):
        log.warning("rejected crypto webhook: bad signature")
        raise HTTPException(401, "invalid signature")

    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(400, "bad payload") from None

    order_id = str(payload.get("order_id") or "")
    payment = await db.scalar(select(Payment).where(Payment.order_id == order_id))
    if payment is None:
        log.warning("webhook for unknown order %s", order_id)
        return {"status": "ignored"}

    status = str(payload.get("payment_status") or "")
    if status in ("finished", "confirmed"):
        tx = payload.get("payin_hash") or payload.get("outcome_hash")
        await billing_service.activate_payment(db, payment, tx)
        # Real-time UI unlock + email
        from app.websocket.manager import manager

        await manager.publish(
            "notifications",
            {
                "type": "subscription_activated",
                "user_id": str(payment.user_id),
                "plan": payment.plan_slug,
            },
        )
        await billing_service.send_activation_email(
            db, payment.user_id, payment.plan_slug
        )
        return {"status": "activated"}

    if status in ("failed", "expired", "refunded"):
        payment.status = "failed" if status == "failed" else status
        await db.commit()
    return {"status": status or "received"}


@webhook_router.post("/coinbase-commerce")
async def coinbase_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    """Coinbase Commerce webhook — non-custodial settlement to merchant wallet.
    Signature is verified BEFORE any database change."""
    body = await request.body()
    signature = request.headers.get("x-cc-webhook-signature")
    if not billing_service.verify_coinbase_signature(body, signature):
        log.warning("rejected coinbase webhook: bad signature")
        raise HTTPException(401, "invalid signature")

    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(400, "bad payload") from None

    event = payload.get("event") or {}
    etype = event.get("type") or ""
    data = event.get("data") or {}
    meta = data.get("metadata") or {}
    order_id = str(meta.get("order_id") or data.get("order_id") or "")

    if etype not in ("charge:confirmed", "charge:resolved"):
        return {"status": "ignored", "event": etype}

    payment = None
    if order_id:
        payment = await db.scalar(select(Payment).where(Payment.order_id == order_id))
    if payment is None and data.get("code"):
        payment = await db.scalar(select(Payment).where(Payment.payment_id == str(data["code"])))
    if payment is None:
        log.warning("coinbase webhook for unknown charge %s", data.get("code"))
        return {"status": "ignored"}

    # Only activate when the charge reports payments received
    payments_recv = data.get("payments") or []
    if payments_recv:
        tx = payments_recv[0].get("transaction_id") or payments_recv[0].get("network")
        await billing_service.activate_payment(db, payment, tx)
        from app.websocket.manager import manager

        await manager.publish(
            "notifications",
            {
                "type": "subscription_activated",
                "user_id": str(payment.user_id),
                "plan": payment.plan_slug,
            },
        )
        await billing_service.send_activation_email(
            db, payment.user_id, payment.plan_slug
        )
        return {"status": "activated"}
    return {"status": "awaiting_payment"}
