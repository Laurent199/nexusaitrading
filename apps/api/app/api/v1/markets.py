from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.schemas.market import CandleOut, InstrumentOut, QuoteOut
from app.services import market_service

router = APIRouter()


@router.get("", response_model=list[InstrumentOut])
async def list_markets(db: AsyncSession = Depends(get_db)):
    return await market_service.list_instruments(db)


@router.get("/sources/status")
async def sources_status(db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select

    from app.models.market import DataSource

    try:
        rows = (await db.scalars(select(DataSource).order_by(DataSource.name))).all()
        return {
            "sources": [
                {
                    "id": str(s.id),
                    "name": s.name,
                    "provider_type": s.provider_type,
                    "enabled": s.enabled,
                }
                for s in rows
            ]
        }
    except Exception:
        return {"sources": []}


@router.get("/{symbol}", response_model=InstrumentOut)
async def get_market(symbol: str, db: AsyncSession = Depends(get_db)):
    instrument = await market_service.get_instrument_by_symbol(db, symbol)
    if instrument is None:
        raise HTTPException(404, "Instrument not found")
    return instrument


@router.get("/{symbol}/candles", response_model=list[CandleOut])
async def get_candles(
    symbol: str,
    timeframe: str = Query("M5", pattern="^(M1|M5|M15|M30|H1|H4|D1)$"),
    limit: int = Query(500, ge=1, le=2000),
    db: AsyncSession = Depends(get_db),
):
    instrument = await market_service.get_instrument_by_symbol(db, symbol)
    if instrument is None:
        raise HTTPException(404, "Instrument not found")
    return await market_service.get_candles(
        db, instrument.id, timeframe, limit, symbol=instrument.symbol
    )


@router.get("/{symbol}/quote", response_model=QuoteOut)
async def get_quote(symbol: str):
    return await market_service.get_quote(symbol)
