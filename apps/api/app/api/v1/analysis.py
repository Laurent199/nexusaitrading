from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.schemas.signal import AnalysisOut
from app.services import market_service, signal_service, ta

router = APIRouter()


def _summarize(indicators: dict, direction: str, has_signal: bool) -> str:
    if not indicators:
        return "Not enough candle data to compute indicators."
    parts = []
    rsi = indicators.get("rsi_14")
    if rsi is not None:
        parts.append(f"RSI-14 {rsi:.1f}")
    close = indicators.get("close")
    ema20, ema50 = indicators.get("ema_20"), indicators.get("ema_50")
    if close and ema20 and ema50:
        regime = "above" if close > ema50 else "below"
        parts.append(f"price {regime} EMA-50")
    if indicators.get("above_ema20") and indicators.get("above_ema50"):
        parts.append("short-term trend aligned up")
    elif not indicators.get("above_ema20") and not indicators.get("above_ema50"):
        parts.append("short-term trend aligned down")
    else:
        parts.append("mixed trend structure")
    basis = "Stored model signal" if has_signal else "Indicator read"
    return f"{basis} {direction}. " + "; ".join(parts) + "."


@router.get("/{symbol}", response_model=AnalysisOut)
async def analysis(symbol: str, timeframe: str = "M5", db: AsyncSession = Depends(get_db)):
    instrument = await market_service.get_instrument_by_symbol(db, symbol)
    if instrument is None:
        raise HTTPException(404, "Instrument not found")
    timeframe = timeframe.upper()

    signals = await signal_service.latest_signals(db, limit=500)
    matching = next(
        (s for s in signals if s.instrument_id == instrument.id and s.timeframe == timeframe),
        None,
    )

    candles = await market_service.get_candles(
        db, instrument.id, timeframe, limit=300, symbol=instrument.symbol
    )
    indicators = ta.compute_indicators(candles)

    direction = matching.direction if matching else "WAIT"
    return AnalysisOut(
        symbol=instrument.symbol,
        timeframe=timeframe,
        direction=direction,
        summary=_summarize(indicators, direction, matching is not None),
        indicators=indicators,
        signal=matching,
    )


@router.get("/models/status")
async def models_status(db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select

    from app.models.ai import AiModel

    result = await db.scalars(select(AiModel).order_by(AiModel.created_at.desc()).limit(10))
    return {"models": [{"id": str(m.id), "name": m.model_name, "version": m.version, "status": m.status} for m in result]}
