from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_db
from app.models import User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserOut
from app.services.auth_service import AuthError, authenticate, register_user

router = APIRouter()


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    try:
        return await register_user(
            db, body.email, body.password, body.full_name,
            partner_code=body.partner_code, referral_code=body.referral_code,
        )
    except AuthError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e))


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    try:
        user, token = await authenticate(db, body.email, body.password)
    except AuthError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e))
    return TokenResponse(access_token=token)


@router.post("/logout")
async def logout():
    # JWT is stateless; client discards the token. Session revocation
    # lands with the user_sessions table in a later sprint.
    return {"detail": "Logged out"}


@router.post("/refresh", response_model=TokenResponse)
async def refresh(user: User = Depends(get_current_user)):
    from app.security import create_access_token

    return TokenResponse(access_token=create_access_token(user.id))
