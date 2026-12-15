from fastapi import APIRouter

from app.api.v1 import (
    accounts,
    admin,
    analysis,
    assistant,
    auth,
    billing,
    hosted_mt5,
    integrations,
    markets,
    signal_webhook,
    signals,
    trading,
    users,
)

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(users.router, prefix="/users", tags=["users"])
api_router.include_router(markets.router, prefix="/markets", tags=["markets"])
api_router.include_router(signals.router, prefix="/signals", tags=["signals"])
api_router.include_router(analysis.router, prefix="/analysis", tags=["analysis"])
api_router.include_router(assistant.router, prefix="/assistant", tags=["assistant"])
api_router.include_router(trading.router, prefix="/trading", tags=["trading"])
api_router.include_router(signal_webhook.router, prefix="/trading", tags=["signals-webhook"])
api_router.include_router(accounts.router, prefix="/accounts", tags=["accounts"])
api_router.include_router(admin.router, prefix="/admin", tags=["admin"])
api_router.include_router(hosted_mt5.router, prefix="/internal/hosted-mt5", tags=["internal-hosted-mt5"])
api_router.include_router(billing.router, prefix="/billing", tags=["billing"])
api_router.include_router(integrations.router, tags=["integrations"])
