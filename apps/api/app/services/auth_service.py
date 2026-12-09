from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.security import create_access_token, hash_password, verify_password


class AuthError(Exception):
    pass


async def register_user(db: AsyncSession, email: str, password: str, full_name: str | None) -> User:
    existing = await db.scalar(select(User).where(User.email == email.lower()))
    if existing:
        raise AuthError("Email already registered")
    user = User(email=email.lower(), password_hash=hash_password(password), full_name=full_name)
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
