from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.security import create_access_token, hash_password, verify_password


class AuthError(Exception):
    pass


_DISPOSABLE_DOMAINS = {
    "mailinator.com", "guerrillamail.com", "guerrillamail.net", "sharklasers.com",
    "10minutemail.com", "10minutemail.net", "tempmail.com", "temp-mail.org",
    "yopmail.com", "yopmail.fr", "throwawaymail.com", "getnada.com", "nada.email",
    "maildrop.cc", "dispostable.com", "trashmail.com", "trashmail.net",
    "fakeinbox.com", "mintemail.com", "tempinbox.com", "mohmal.com",
    "emailondeck.com", "burnermail.io", "anonaddy.com", "simplelogin.com",
    "tempmailo.com", "tmpmail.org", "tmpmail.net", "emailfake.com",
    "moakt.com", "zoemail.org", "cock.li", "inboxkitten.com",
}


def _check_email_real(email: str) -> None:
    """Reject obviously disposable/invalid emails. Full deliverability
    verification (SMTP/MX) is handled by the email-confirmation flow."""
    domain = email.rsplit("@", 1)[-1].lower()
    if domain in _DISPOSABLE_DOMAINS:
        raise AuthError("Please use a real email address — disposable emails are not allowed")
    if len(domain) < 4 or "." not in domain:
        raise AuthError("Please enter a valid email address")


def _gen_referral_code(user_id) -> str:
    return f"nxs-{str(user_id).replace('-', '')[:10]}"


async def register_user(
    db: AsyncSession, email: str, password: str, full_name: str | None,
    partner_code: str | None = None, referral_code: str | None = None,
) -> User:
    existing = await db.scalar(select(User).where(User.email == email.lower()))
    if existing:
        raise AuthError("Email already registered")
    _check_email_real(email)

    # Attribution: partner (broker) code wins, then another user's referral code
    partner_id = None
    referred_by = None
    code = (referral_code or partner_code or "").strip().lower()
    if code:
        from app.services.billing_service import resolve_partner

        partner = await resolve_partner(db, code)
        if partner is not None:
            partner_id = partner.id
        else:
            referrer = await db.scalar(
                select(User).where(User.referral_code == code)
            )
            if referrer is not None:
                referred_by = referrer.id

    user = User(
        id=uuid4(),
        email=email.lower(),
        password_hash=hash_password(password),
        full_name=full_name,
        partner_id=partner_id,
        referred_by=referred_by,
        referral_code="",
    )
    user.referral_code = _gen_referral_code(user.id)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def authenticate(db: AsyncSession, email: str, password: str) -> tuple[User, str]:
    user = await db.scalar(select(User).where(User.email == email.lower()))
    if user is None or not verify_password(password, user.password_hash):
        raise AuthError("Invalid credentials")
    if user.status != "active":
        raise AuthError("Account is not active")
    return user, create_access_token(user.id)


async def get_user(db: AsyncSession, user_id: UUID) -> User | None:
    return await db.get(User, user_id)
