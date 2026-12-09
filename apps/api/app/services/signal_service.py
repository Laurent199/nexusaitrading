"""Signal service.

Reads stored predictions from Postgres. Degrades to an empty list when the
database is unreachable so the terminal still loads. The AI engine
(Sprint 3) is the only writer of predictions.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Instrument, Prediction
from app.models.ai import PredictionResult
from app.schemas.signal import SignalOut


async def latest_signals(db: AsyncSession, limit: int = 50) -> list[SignalOut]:
    try:
        result = await db.execute(
            select(Prediction, Instrument.symbol)
            .join(Instrument, Instrument.id == Prediction.instrument_id)
            .where(Prediction.status == "active")
            .order_by(Prediction.generated_at.desc())
            .limit(limit)
        )
        return [_to_signal(pred, symbol) for pred, symbol in result.all()]
    except Exception:
        return []


async def signal_history(db: AsyncSession, symbol: str | None = None, limit: int = 100):
    stmt = (
        select(Prediction, PredictionResult, Instrument.symbol)
        .join(Instrument, Instrument.id == Prediction.instrument_id)
        .outerjoin(PredictionResult, PredictionResult.prediction_id == Prediction.id)
        .order_by(Prediction.generated_at.desc())
        .limit(limit)
    )
    if symbol:
        stmt = stmt.where(Instrument.symbol == symbol.upper())
    try:
        return (await db.execute(stmt)).all()
    except Exception:
        return []


def _to_signal(pred: Prediction, symbol: str) -> SignalOut:
    return SignalOut(
        id=pred.id,
        instrument_id=pred.instrument_id,
        symbol=symbol,
        timeframe=pred.timeframe,
        direction=pred.direction,
        probability_up=float(pred.probability_up) if pred.probability_up is not None else None,
        probability_down=float(pred.probability_down) if pred.probability_down is not None else None,
        entry_reference=float(pred.entry_reference) if pred.entry_reference is not None else None,
        target_price=float(pred.target_price) if pred.target_price is not None else None,
        stop_loss=float(pred.stop_loss) if pred.stop_loss is not None else None,
        take_profit=float(pred.take_profit) if pred.take_profit is not None else None,
        generated_at=pred.generated_at,
        target_time=pred.target_time,
        status=pred.status,
    )


async def get_signal(db: AsyncSession, signal_id: uuid.UUID) -> SignalOut | None:
    try:
        result = await db.execute(
            select(Prediction, Instrument.symbol)
            .join(Instrument, Instrument.id == Prediction.instrument_id)
            .where(Prediction.id == signal_id)
        )
        row = result.first()
    except Exception:
        return None
    if row is None:
        return None
    pred, symbol = row
    return _to_signal(pred, symbol)
