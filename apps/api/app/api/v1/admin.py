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
            "metadata": m.metadata_,
        }
        for m in result
    ]


@router.post("/models/{model_id}/promote")
async def promote_model(model_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Promote a model testing -> active. Only 'active' models may feed
    automated execution (Sprint 5 gate)."""
    _require_admin(user)
    import uuid

    model = await db.get(AiModel, uuid.UUID(model_id))
    if model is None:
        raise HTTPException(404, "Model not found")
    model.status = "active"
    await db.commit()
    return {"id": model_id, "status": "active"}
