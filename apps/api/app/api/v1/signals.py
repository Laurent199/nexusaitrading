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
    """Real accuracy stats from evaluated predictions."""
    from sqlalchemy import func, select

    from app.models import Instrument
    from app.models.ai import Prediction, PredictionResult

    try:
        rows = (
            await db.execute(
                select(
                    Instrument.symbol,
                    Prediction.timeframe,
                    func.count().label("total"),
                    func.count().filter(PredictionResult.directional_correct.is_(True)).label("correct"),
                )
                .join(PredictionResult, PredictionResult.prediction_id == Prediction.id)
                .join(Instrument, Instrument.id == Prediction.instrument_id)
                .group_by(Instrument.symbol, Prediction.timeframe)
            )
        ).all()
        overall = (
            await db.execute(
                select(
                    func.count(),
                    func.count().filter(PredictionResult.directional_correct.is_(True)),
                )
                .select_from(PredictionResult)
            )
        ).one()
    except Exception:
        return {
            "evaluated": 0,
            "directional_accuracy": None,
            "by_market": [],
            "trading": {},
            "equity_curve": [],
        }

    total, correct = overall

    # Realized trading stats from reconciled broker deals
    trading = {}
    trade_marks = []
    try:
        from app.models.trading import Trade

        t = (
            await db.execute(
                select(
                    func.count(),
                    func.count().filter(Trade.profit_loss > 0),
                    func.count().filter(Trade.profit_loss < 0),
                    func.coalesce(func.sum(Trade.profit_loss), 0),
                    func.coalesce(
                        func.sum(Trade.profit_loss).filter(Trade.profit_loss > 0), 0
                    ),
                    func.coalesce(
                        -func.sum(Trade.profit_loss).filter(Trade.profit_loss < 0), 0
                    ),
                ).where(Trade.profit_loss.is_not(None))
            )
        ).one()
        closed, wins, losses, pnl, gross_win, gross_loss = t
        trading = {
            "closed_trades": closed,
            "wins": wins,
            "losses": losses,
            "win_rate": round(wins / closed, 4) if closed else None,
            "total_pnl": round(float(pnl), 2),
            "profit_factor": round(float(gross_win) / float(gross_loss), 4)
            if gross_loss
            else None,
        }

        # Equity curve: cumulative realized P/L over closed trades
        curve_rows = (
            await db.execute(
                select(Trade.closed_at, Trade.profit_loss)
                .where(Trade.profit_loss.is_not(None), Trade.closed_at.is_not(None))
                .order_by(Trade.closed_at)
            )
        ).all()
        equity_curve = []
        trade_marks = []
        running = 0.0
        for closed_at, pl in curve_rows:
            running += float(pl)
            equity_curve.append(
                {"time": closed_at.isoformat(), "cumulative_pnl": round(running, 2)}
            )
            trade_marks.append(
                {"time": closed_at.isoformat(), "pnl": round(float(pl), 2)}
            )
    except Exception:
        equity_curve = []
        trade_marks = []

    return {
        "evaluated": total,
        "directional_accuracy": round(correct / total, 4) if total else None,
        "by_market": [
            {
                "symbol": r.symbol,
                "timeframe": r.timeframe,
                "evaluated": r.total,
                "accuracy": round(r.correct / r.total, 4) if r.total else None,
            }
            for r in rows
        ],
        "trading": trading,
        "equity_curve": equity_curve,
        "trade_marks": trade_marks,
    }


@router.get("/{signal_id}", response_model=SignalOut)
async def get_signal(signal_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    signal = await signal_service.get_signal(db, signal_id)
    if signal is None:
        raise HTTPException(404, "Signal not found")
    return signal
