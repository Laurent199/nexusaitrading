"""Crypto billing: plan catalog, non-custodial checkout, signed webhooks, expiry.

Providers (PAYMENT_PROVIDER env, default nowpayments):
    nowpayments   NOWPayments API — crypto checkout, IPN webhook (HMAC-SHA512).
                  Funds settle to the payout wallet configured in the
                  NOWPayments dashboard (non-custodial payout).
    coinbase      Coinbase Commerce — non-custodial; charges settle directly
                  to the wallet addresses configured in the Coinbase
                  Commerce dashboard. Webhook signed with HMAC-SHA256.

Manual rail: admin-managed `payment_addresses` shown at checkout as
"direct transfer"; admin confirms on-chain receipt via /admin/payments.

Env:
    PAYMENT_PROVIDER         nowpayments | coinbase (default nowpayments)
    NOWPAYMENTS_API_KEY      server-side API key (never expose to client)
    NOWPAYMENTS_IPN_SECRET   secret used to verify x-nowpayments-sig (HMAC-SHA512)
    COINBASE_COMMERCE_API_KEY        CDP commerce API key (secret key)
    COINBASE_COMMERCE_WEBHOOK_SECRET webhook signing secret from Coinbase dashboard
    PAYMENT_SUCCESS_URL      where users land after paying (default web /pricing?paid=1)
    PAYMENT_CANCEL_URL       where users land on cancel (default web /pricing)
    APP_BASE_URL             public API base for webhook callbacks
    SMTP_HOST/PORT/USER/PASS/FROM  optional — emails are logged when unset
"""

import hashlib
import hmac
import json
import logging
import os
import smtplib
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import httpx
import qrcode
import qrcode.image.svg
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Partner, Payment, PaymentAddress, SubscriptionPlan, User, UserSubscription

log = logging.getLogger("nexus.billing")
settings = get_settings()

NOWPAYMENTS_API = "https://api.nowpayments.io"
COINBASE_COMMERCE_API = "https://api.commerce.coinbase.com"
USDT_TRCE20 = "usdttrc20"


def payment_provider() -> str:
    return _env("PAYMENT_PROVIDER", "nowpayments").strip().lower()
CHECKOUT_RATE_LIMIT = 5          # checkouts per user per hour
CHECKOUT_WINDOW_SEC = 3600
TRON_WARN = (
    "Only send USDT via the TRC-20 network. "
    "Sending via the wrong network will result in permanent loss of funds."
)

# slug -> (price per month USD, price per year USD (20% off))
TOPUP_UNIT_PRICE_USD = float(settings.topup_unit_price_usd or 1.0)
TOPUP_MAX_UNITS = 500

_checkout_hits: dict[str, list[float]] = {}


def checkout_rate_limited(user_id: str) -> bool:
    now = time.time()
    hits = [t for t in _checkout_hits.get(user_id, []) if now - t < CHECKOUT_WINDOW_SEC]
    _checkout_hits[user_id] = hits
    if len(hits) >= CHECKOUT_RATE_LIMIT:
        return True
    hits.append(now)
    return False


def _env(name: str, default: str = "") -> str:
    val = os.environ.get(name)
    if val:
        return val
    field = getattr(settings, name.lower(), None)
    return str(field) if field not in (None, "") else default


def api_configured() -> bool:
    if payment_provider() == "coinbase":
        return bool(_env("COINBASE_COMMERCE_API_KEY"))
    return bool(_env("NOWPAYMENTS_API_KEY"))


async def list_plans(db: AsyncSession) -> list[SubscriptionPlan]:
    rows = await db.scalars(
        select(SubscriptionPlan)
        .where(SubscriptionPlan.is_active.is_(True))
        .order_by(SubscriptionPlan.sort_order)
    )
    return list(rows)


def plan_public(p: SubscriptionPlan) -> dict:
    return {
        "slug": p.slug,
        "name": p.name,
        "price_usd": float(p.price_usd),
        "interval": p.interval,
        "yearly_price_usd": round(float(p.price_usd) * 12 * 0.8, 2) if p.interval == "month" else None,
        "yearly_discount_pct": 20 if p.interval == "month" else 0,
        "live_accounts": p.live_accounts,
        "demo_accounts": p.demo_accounts,
        "max_sessions": p.max_sessions,
        "ai_tier": p.ai_tier,
        "live_execution": p.live_execution,
        "priority_exec": p.priority_exec,
        "telegram_alerts": p.telegram_alerts,
        "api_access": p.api_access,
        "support_level": p.support_level,
        "features": p.features or [],
    }


async def get_subscription(db: AsyncSession, user_id) -> dict:
    sub = await db.scalar(select(UserSubscription).where(UserSubscription.user_id == user_id))
    plan = None
    if sub is not None:
        plan = await db.get(SubscriptionPlan, sub.plan_slug)
    effective = sub if (sub and sub.status == "active") else None
    expired = bool(sub and sub.expires_at and sub.expires_at < datetime.now(timezone.utc))
    if expired and sub:
        effective = None
    return {
        "plan": plan_public(plan) if plan else None,
        "status": "expired" if expired else (sub.status if sub else "none"),
        "plan_slug": sub.plan_slug if sub else "starter",
        "billing_cycle": sub.billing_cycle if sub else "none",
        "expires_at": sub.expires_at.isoformat() if sub and sub.expires_at else None,
        "usage_credits": sub.usage_credits if sub else 0,
        "live_execution": bool(effective and plan and plan.live_execution),
    }


async def resolve_partner(db: AsyncSession, code: str | None):
    """Look up an active partner by referral code. Returns None if invalid."""
    if not code:
        return None
    partner = await db.scalar(
        select(Partner).where(Partner.code == code.strip().lower())
    )
    if partner is None or partner.status != "active":
        return None
    return partner


async def partner_for_user(db: AsyncSession, user: User, code: str | None):
    """Checkout attribution: explicit ?ref code wins, else the partner the
    user registered with."""
    partner = await resolve_partner(db, code)
    if partner is not None:
        return partner
    if user.partner_id:
        registered = await db.get(Partner, user.partner_id)
        if registered is not None and registered.status == "active":
            return registered
    return None


async def create_checkout(
    db: AsyncSession, user: User, plan_slug: str, cycle: str = "month",
    units: int = 0, partner_code: str | None = None,
) -> dict:
    """Create a NOWPayments payment; returns pay address/amount + QR svg."""
    partner = await partner_for_user(db, user, partner_code)
    if plan_slug == "topup":
        units = max(1, min(int(units or 1), TOPUP_MAX_UNITS))
        amount_usd = round(TOPUP_UNIT_PRICE_USD * units, 2)
        plan_name = f"Usage Top-Up ({units} executions)"
        description = f"NEXUS usage credits x{units}"
        metadata = {"type": "topup", "units": units}
    else:
        plan = await db.get(SubscriptionPlan, plan_slug)
        if plan is None or not plan.is_active or plan.slug == "starter":
            raise ValueError("invalid plan")
        if cycle == "year" and plan.interval == "month":
            amount_usd = round(float(plan.price_usd) * 12 * 0.8, 2)
        else:
            cycle = "month"
            amount_usd = float(plan.price_usd)
        units = 0
        plan_name = f"{plan.name} ({'yearly' if cycle == 'year' else 'monthly'})"
        description = f"NEXUS {plan_name} subscription"
        metadata = {"type": "subscription", "plan": plan.slug, "cycle": cycle}

    order_id = f"nxs-{user.id.hex[:12]}-{int(time.time())}"
    base = _env("APP_BASE_URL", "http://localhost:8000")
    payment = Payment(
        user_id=user.id,
        plan_slug=plan_slug,
        billing_cycle="topup" if plan_slug == "topup" else cycle,
        amount_usd=amount_usd,
        status="pending",
        order_id=order_id,
        method=payment_provider(),
        partner_id=partner.id if partner else None,
        referrer_user_id=user.referred_by,
        metadata_={**metadata, "partner_code": partner.code} if partner else metadata,
    )
    db.add(payment)
    await db.flush()

    if payment_provider() == "coinbase":
        return await _coinbase_checkout(db, payment, amount_usd, description, metadata, order_id, plan_name, base)
    return await _nowpayments_checkout(db, payment, amount_usd, description, metadata, order_id, plan_name, base)


async def _nowpayments_checkout(
    db, payment, amount_usd, description, metadata, order_id, plan_name, base
) -> dict:
    api_key = _env("NOWPAYMENTS_API_KEY")
    payload = {
        "price_amount": amount_usd,
        "price_currency": "usd",
        "pay_currency": USDT_TRCE20,
        "order_id": order_id,
        "order_description": description,
        "ipn_callback_url": f"{base}/api/webhooks/crypto-payment",
        "success_url": _env("PAYMENT_SUCCESS_URL", "http://localhost:3000/pricing?paid=1"),
        "cancel_url": _env("PAYMENT_CANCEL_URL", "http://localhost:3000/pricing"),
    }
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post(
            f"{NOWPAYMENTS_API}/v1/payment",
            json=payload,
            headers={"x-api-key": api_key},
        )
    if resp.status_code >= 400:
        payment.status = "failed"
        payment.metadata_ = {**metadata, "provider_error": resp.text[:500]}
        await db.commit()
        raise RuntimeError(f"payment provider error: {resp.status_code}")

    data = resp.json()
    payment.payment_id = str(data.get("payment_id") or "")
    payment.pay_address = data.get("pay_address")
    payment.crypto_amount = data.get("pay_amount")
    payment.pay_currency = data.get("pay_currency") or USDT_TRCE20
    payment.metadata_ = {
        **metadata,
        "expiration_estimate_date": data.get("expiration_estimate_date"),
    }
    await db.commit()

    return {
        "order_id": order_id,
        "payment_id": payment.payment_id,
        "provider": "nowpayments",
        "plan": plan_name,
        "amount_usd": amount_usd,
        "crypto_amount": float(payment.crypto_amount) if payment.crypto_amount else None,
        "currency": payment.pay_currency,
        "pay_address": payment.pay_address,
        "qr_svg": _qr_svg(payment.pay_address) if payment.pay_address else "",
        "network_warning": TRON_WARN,
        "expires_at": payment.metadata_.get("expiration_estimate_date"),
    }


async def _coinbase_checkout(
    db, payment, amount_usd, description, metadata, order_id, plan_name, base
) -> dict:
    """Coinbase Commerce charge — non-custodial, settles to merchant wallet
    configured in the Coinbase Commerce dashboard."""
    api_key = _env("COINBASE_COMMERCE_API_KEY")
    payload = {
        "name": plan_name,
        "description": description,
        "pricing_type": "fixed_price",
        "local_price": {"amount": f"{amount_usd:.2f}", "currency": "USD"},
        "metadata": {"order_id": order_id, **metadata},
        "redirect_url": _env("PAYMENT_SUCCESS_URL", "http://localhost:3000/pricing?paid=1"),
        "cancel_url": _env("PAYMENT_CANCEL_URL", "http://localhost:3000/pricing"),
    }
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post(
            f"{COINBASE_COMMERCE_API}/charges",
            json=payload,
            headers={"X-CC-Api-Key": api_key, "Content-Type": "application/json"},
        )
    if resp.status_code >= 400:
        payment.status = "failed"
        payment.metadata_ = {**metadata, "provider_error": resp.text[:500]}
        await db.commit()
        raise RuntimeError(f"payment provider error: {resp.status_code}")

    data = resp.json().get("data", {})
    hosted_url = data.get("hosted_url")
    payment.payment_id = str(data.get("code") or data.get("id") or "")
    # First available payment address (customer picks network on hosted page)
    payments_opts = data.get("payments") or []
    if payments_opts:
        first = payments_opts[0]
        payment.pay_address = first.get("address")
        payment.pay_currency = (first.get("network") or "").upper() or None
        payment.crypto_amount = first.get("amount")
    payment.metadata_ = {**metadata, "charge_code": data.get("code"), "hosted_url": hosted_url}
    await db.commit()

    return {
        "order_id": order_id,
        "payment_id": payment.payment_id,
        "provider": "coinbase",
        "plan": plan_name,
        "amount_usd": amount_usd,
        "crypto_amount": float(payment.crypto_amount) if payment.crypto_amount else None,
        "currency": payment.pay_currency,
        "pay_address": payment.pay_address,
        "hosted_url": hosted_url,
        "qr_svg": _qr_svg(hosted_url) if hosted_url else "",
        "network_warning": (
            "Pay through the secure Coinbase Commerce checkout — funds settle "
            "directly to the merchant wallet. Only pay the exact amount shown."
        ),
        "expires_at": None,
    }


async def list_payment_addresses(db: AsyncSession) -> list[PaymentAddress]:
    rows = await db.scalars(
        select(PaymentAddress)
        .where(PaymentAddress.enabled.is_(True))
        .order_by(PaymentAddress.sort_order, PaymentAddress.created_at)
    )
    return list(rows)


def address_public(a: PaymentAddress) -> dict:
    return {
        "id": str(a.id),
        "currency": a.currency,
        "network": a.network,
        "address": a.address,
        "label": a.label,
    }


def _qr_svg(text: str) -> str:
    try:
        img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage)
        import io

        buf = io.BytesIO()
        img.save(buf)
        return buf.getvalue().decode("utf-8")
    except Exception:
        log.exception("QR generation failed")
        return ""


async def create_manual_checkout(
    db: AsyncSession,
    user: User,
    plan_slug: str,
    cycle: str,
    units: int,
    address_id,
    partner_code: str | None = None,
) -> dict:
    """Direct-transfer checkout: user sends crypto to an admin-managed address.
    Activation happens when an admin confirms the on-chain payment."""
    partner = await partner_for_user(db, user, partner_code)
    addr = await db.get(PaymentAddress, address_id)
    if addr is None or not addr.enabled:
        raise ValueError("payment address not available")

    if plan_slug == "topup":
        units = max(1, min(int(units or 1), TOPUP_MAX_UNITS))
        amount_usd = round(TOPUP_UNIT_PRICE_USD * units, 2)
        metadata = {"type": "topup", "units": units}
        plan_name = f"Usage Top-Up ({units} executions)"
    else:
        plan = await db.get(SubscriptionPlan, plan_slug)
        if plan is None or not plan.is_active or plan.slug == "starter":
            raise ValueError("invalid plan")
        if cycle == "year" and plan.interval == "month":
            amount_usd = round(float(plan.price_usd) * 12 * 0.8, 2)
            cycle = "year"
        else:
            cycle = "month"
            amount_usd = float(plan.price_usd)
        units = 0
        metadata = {"type": "subscription", "plan": plan.slug, "cycle": cycle}
        plan_name = f"{plan.name} ({'yearly' if cycle == 'year' else 'monthly'})"

    order_id = f"nxm-{user.id.hex[:12]}-{int(time.time())}"
    payment = Payment(
        user_id=user.id,
        plan_slug=plan_slug,
        billing_cycle="topup" if plan_slug == "topup" else cycle,
        amount_usd=amount_usd,
        status="pending",
        order_id=order_id,
        method="manual",
        network=addr.network,
        partner_id=partner.id if partner else None,
        referrer_user_id=user.referred_by,
        pay_currency=addr.currency,
        crypto_amount=None,  # user chooses exact amount; USD value is authoritative
        pay_address=addr.address,
        metadata_={**metadata, "address_label": addr.label, "address_id": str(addr.id)},
    )
    db.add(payment)
    await db.commit()

    return {
        "order_id": order_id,
        "plan": plan_name,
        "amount_usd": amount_usd,
        "currency": addr.currency,
        "network": addr.network,
        "pay_address": addr.address,
        "qr_svg": _qr_svg(addr.address),
        "network_warning": TRON_WARN if addr.network.lower() in ("trc20", "tron") else (
            f"Send only {addr.currency.upper()} via the {addr.network.upper()} network. "
            "Wrong network or token = permanent loss of funds."
        ),
        "expires_at": None,
        "method": "manual",
        "note": "Send the exact USD-equivalent amount shown. An admin will confirm your payment and activate the plan automatically once verified on-chain.",
    }


def verify_coinbase_signature(body: bytes, signature: str | None) -> bool:
    """Coinbase Commerce: X-CC-Webhook-Signature = HMAC-SHA256 hex of raw body."""
    secret = _env("COINBASE_COMMERCE_WEBHOOK_SECRET")
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def verify_ipn_signature(body: bytes, signature: str | None) -> bool:
    """NOWPayments IPN: HMAC-SHA512 over the JSON body with sorted keys."""
    secret = _env("NOWPAYMENTS_IPN_SECRET")
    if not secret or not signature:
        return False
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return False
    sorted_payload = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    expected = hmac.new(secret.encode(), sorted_payload.encode(), hashlib.sha512).hexdigest()
    return hmac.compare_digest(expected, signature)


async def activate_payment(db: AsyncSession, payment: Payment, tx_hash: str | None) -> bool:
    """Mark payment finished and grant the plan/credits. Idempotent."""
    if payment.status == "finished":
        return True
    now = datetime.now(timezone.utc)
    payment.status = "finished"
    payment.paid_at = now
    payment.tx_hash = tx_hash

    meta = payment.metadata_ or {}
    sub = await db.scalar(
        select(UserSubscription).where(UserSubscription.user_id == payment.user_id)
    )
    if meta.get("type") == "topup":
        units = int(meta.get("units") or 0)
        if sub is None:
            sub = UserSubscription(
                user_id=payment.user_id, plan_slug="starter", usage_credits=units
            )
            db.add(sub)
        else:
            sub.usage_credits = (sub.usage_credits or 0) + units
        sub.status = "active"
    else:
        plan_slug = meta.get("plan") or payment.plan_slug
        cycle = meta.get("cycle") or payment.billing_cycle
        days = 365 if cycle == "year" else 30
        expires = now + timedelta(days=days)
        if sub is None:
            sub = UserSubscription(
                user_id=payment.user_id,
                plan_slug=plan_slug,
                status="active",
                billing_cycle=cycle,
                expires_at=expires,
            )
            db.add(sub)
        else:
            # Stack onto remaining time if still active, else fresh period.
            base = sub.expires_at if (sub.expires_at and sub.expires_at > now) else now
            sub.plan_slug = plan_slug
            sub.billing_cycle = cycle
            sub.status = "active"
            sub.expires_at = base + timedelta(days=days)
    await db.commit()
    return True


async def expire_subscriptions(db: AsyncSession) -> list[dict]:
    """Downgrade expired paid subs to starter; disable live execution."""
    now = datetime.now(timezone.utc)
    rows = await db.scalars(
        select(UserSubscription).where(
            UserSubscription.status == "active",
            UserSubscription.expires_at.isnot(None),
            UserSubscription.expires_at < now,
            UserSubscription.plan_slug != "starter",
        )
    )
    expired = []
    for sub in rows:
        sub.plan_slug = "starter"
        sub.status = "expired"
        sub.expires_at = now
        # Revoke live execution on the user's MT5 accounts.
        from app.models.trading import ExecutionSetting, TradingAccount

        acct_ids = await db.scalars(
            select(TradingAccount.id).where(TradingAccount.user_id == sub.user_id)
        )
        for aid in acct_ids:
            await db.execute(
                update(ExecutionSetting)
                .where(ExecutionSetting.account_id == aid)
                .values(enabled=False, require_confirmation=True)
            )
        expired.append({"user_id": str(sub.user_id), "plan": sub.plan_slug})
        await _send_email(
            sub.user_id,
            "NEXUS subscription expired",
            "Your paid plan has expired and your account was downgraded to Starter. "
            "Live execution is disabled. Renew at /pricing to restore access.",
            db,
        )
    if expired:
        await db.commit()
    return expired


async def _send_email(user_id, subject: str, body: str, db: AsyncSession) -> None:
    host = _env("SMTP_HOST")
    user = await db.get(User, user_id)
    to = user.email if user else None
    if not host or not to:
        log.info("email (no SMTP) to=%s subject=%s", to, subject)
        return
    msg = EmailMessage()
    msg["From"] = _env("SMTP_FROM", _env("SMTP_USER", "noreply@nexus.local"))
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(host, int(_env("SMTP_PORT", "587")), timeout=15) as smtp:
            smtp.starttls()
            user_ = _env("SMTP_USER")
            if user_:
                smtp.login(user_, _env("SMTP_PASS"))
            smtp.send_message(msg)
    except Exception:
        log.exception("failed to send email to %s", to)


async def send_activation_email(db: AsyncSession, user_id, plan_name: str) -> None:
    await _send_email(
        user_id,
        "NEXUS subscription activated",
        f"Payment received — {plan_name} is now active on your account. "
        "Your dashboard has been updated.",
        db,
    )
