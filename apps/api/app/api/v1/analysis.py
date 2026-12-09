from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.schemas.signal import AnalysisOut
from app.services import market_service, signal_service, ta

router = APIRouter()


@router.get("/{symbol}", response_model=AnalysisOut)
async def analysis(symbol: str, timeframe: str = "M5", db: AsyncSession = Depends(get_db)):
    instrument = await market_service.get_instrument_by_symbol(db, symbol)
    if instrument is None:
        raise HTTPException(404, "Instrument not found")

    signals = await signal_service.latest_signals(db, limit=500)
    matching = next(
        (s for s in signals if s.instrument_id == instrument.id and s.timeframe == timeframe),
        None,
    )

    candles = await market_service.get_candles(
        db, instrument.id, timeframe, limit=200, symbol=instrument.symbol
    )
    indicators = ta.compute_indicators(candles)

    if matching is None:
        summary = "No active model signal for this market/timeframe."
    else:
        conf = matching.probability_up if matching.direction == "BUY" else matching.probability_down
        parts = [f"{matching.direction} signal"]
        if conf is not None:
            parts.append(f"confidence {conf * 100:.0f}%")
        if matching.entry_reference is not None:
            parts.append(f"entry {matching.entry_reference:.5f}")
        if matching.stop_loss is not None and matching.take_profit is not None:
            parts.append(f"SL {matching.stop_loss:.5f} / TP {matching.take_profit:.5f}")
        parts.append(f"resolves {matching.target_time.strftime('%H:%M UTC')}")
        summary = " · ".join(parts) + "."

    return AnalysisOut(
        symbol=instrument.symbol,
        timeframe=timeframe,
        direction=matching.direction if matching else "WAIT",
        summary=summary,
        indicators=indicators,
        signal=matching,
    )


@router.get("/models/status")
async def models_status(db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select

    from app.models.ai import AiModel

    result = await db.scalars(select(AiModel).order_by(AiModel.created_at.desc()).limit(10))
    return {"models": [{"id": str(m.id), "name": m.model_name, "version": m.version, "status": m.status} for m in result]}
