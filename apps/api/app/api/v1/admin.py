from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_db
from app.models import User
from app.models.ai import AiModel
from app.models.market import DataSource, Instrument

router = APIRouter()


def _require_admin(user: User):
    if user.role != "admin":
        raise HTTPException(403, "Admin only")


@router.get("/overview")
async def overview(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_admin(user)
    instruments = (await db.scalars(select(Instrument))).all()
    sources = (await db.scalars(select(DataSource))).all()
    models = (await db.scalars(select(AiModel))).all()
    return {
        "instruments": len(instruments),
        "data_sources": [{"name": s.name, "type": s.provider_type, "enabled": s.enabled} for s in sources],
        "ai_models": [{"name": m.model_name, "version": m.version, "status": m.status} for m in models],
    }
