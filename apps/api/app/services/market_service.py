"""Market data service.

Sprint 1 scope: read instruments and candles from Postgres, expose latest
quotes from the MT5 bridge when available. Independent feed adapters and
the candle collector land in Sprint 2.
"""

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Instrument, MarketCandle
from app.schemas.market import QuoteOut

settings = get_settings()


async def list_instruments(db: AsyncSession) -> list[Instrument]:
    result = await db.scalars(select(Instrument).where(Instrument.enabled.is_(True)))
    return list(result)


async def get_instrument_by_symbol(db: AsyncSession, symbol: str) -> Instrument | None:
    return await db.scalar(select(Instrument).where(Instrument.symbol == symbol.upper()))


async def get_candles(
    db: AsyncSession, instrument_id, timeframe: str, limit: int = 500
) -> list[MarketCandle]:
    result = await db.scalars(
        select(MarketCandle)
        .where(MarketCandle.instrument_id == instrument_id, MarketCandle.timeframe == timeframe)
        .order_by(MarketCandle.open_time.desc())
        .limit(limit)
    )
    return list(reversed(result.all()))


async def get_quote(symbol: str) -> QuoteOut:
    """Latest quote. MT5 bridge first; returns nulls if unavailable."""
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(
                f"{settings.mt5_bridge_url}/quote/{symbol.upper()}",
                headers={"Authorization": f"Bearer {settings.mt5_bridge_token}"},
            )
            if resp.status_code == 200:
                data = resp.json()
                return QuoteOut(symbol=symbol.upper(), source="mt5", **data)
    except httpx.HTTPError:
        pass
    return QuoteOut(symbol=symbol.upper(), bid=None, ask=None, source="unavailable", timestamp=None)
