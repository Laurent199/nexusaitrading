import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.schemas.signal import SignalOut
from app.services import signal_service

router = APIRouter()


@router.get("", response_model=list[SignalOut])
async def latest_signals(limit: int = Query(50, ge=1, le=200), db: AsyncSession = Depends(get_db)):
    return await signal_service.latest_signals(db, limit)


@router.get("/history")
async def history(
    symbol: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    rows = await signal_service.signal_history(db, symbol, limit)
    return [
        {
            "signal": s,
            "result": (
                {
                    "actual_close": float(r.actual_close) if r.actual_close is not None else None,
                    "actual_direction": r.actual_direction,
                    "directional_correct": r.directional_correct,
                    "evaluated_at": r.evaluated_at,
                }
                if r
                else None
            ),
        }
        for s, r, _ in rows
    ]


@router.get("/performance")
async def performance(db: AsyncSession = Depends(get_db)):
    # Aggregated by the performance engine; placeholder until Sprint 3+.
    return {"evaluated": 0, "directional_accuracy": None}


@router.get("/{signal_id}", response_model=SignalOut)
async def get_signal(signal_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    signal = await signal_service.get_signal(db, signal_id)
    if signal is None:
        raise HTTPException(404, "Signal not found")
    return signal
