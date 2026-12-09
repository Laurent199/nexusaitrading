from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.schemas.assistant import AssistantChatIn, AssistantChatOut
from app.services import assistant_service

router = APIRouter()


@router.post("/chat", response_model=AssistantChatOut)
async def chat(payload: AssistantChatIn, db: AsyncSession = Depends(get_db)):
    return await assistant_service.chat(
        message=payload.message,
        symbol=payload.symbol,
        timeframe=payload.timeframe,
        db=db,
    )
