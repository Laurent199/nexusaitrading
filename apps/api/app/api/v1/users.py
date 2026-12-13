from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_db
from app.models import User
from app.schemas.auth import UserOut, UserUpdate

router = APIRouter()


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)):
    return user


@router.get("/me/referrals")
async def my_referrals(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Users who registered with this user's referral code."""
    rows = await db.scalars(
        select(User)
        .where(User.referred_by == user.id)
        .order_by(User.created_at.desc())
        .limit(200)
    )
    referred = list(rows)
    return {
        "referral_code": user.referral_code,
        "referral_url": f"/register?ref={user.referral_code}" if user.referral_code else None,
        "count": len(referred),
        "referrals": [
            {
                "email": u.email,
                "full_name": u.full_name,
                "status": u.status,
                "created_at": u.created_at.isoformat() if u.created_at else None,
            }
            for u in referred
        ],
    }


@router.patch("/me", response_model=UserOut)
async def update_me(body: UserUpdate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if body.full_name is not None:
        user.full_name = body.full_name
    await db.commit()
    await db.refresh(user)
    return user
