"""Market data service.

Read path order:
  instruments/candles: Postgres (Supabase) -> Twelve Data live fallback
  quotes:              MT5 bridge -> Twelve Data -> unavailable

Every quote/candle response carries its source so the UI and AI engine
always know which feed produced the price.
"""

import logging
import uuid
from datetime import datetime

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Instrument, MarketCandle
from app.schemas.market import CandleOut, InstrumentOut, QuoteOut

settings = get_settings()
logger = logging.getLogger(__name__)

TWELVE_DATA_BASE = "https://api.twelvedata.com"
TD_INTERVALS = {
    "M1": "1min", "M5": "5min", "M15": "15min", "M30": "30min",
    "H1": "1h", "H4": "4h", "D1": "1day",
}

# Static fallback so the terminal works before/without DB connectivity.
FALLBACK_INSTRUMENTS = [
    InstrumentOut(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, f"nexus:{s}"),
        symbol=s,
        base_currency=s.split("/")[0],
        quote_currency=s.split("/")[1],
        category="metal" if "XAU" in s or "XAG" in s else "forex",
        enabled=True,
    )
    for s in ("EUR/USD", "GBP/USD", "USD/JPY", "XAU/USD")
]


def _compact(s: str) -> str:
    return "".join(ch for ch in s.upper() if ch.isalnum())


def _canonical(symbol: str) -> str:
    """Map 'EURUSD'/'eur-usd'/'EUR/USD' to canonical 'EUR/USD'."""
    c = _compact(symbol)
    for inst in FALLBACK_INSTRUMENTS:
        if _compact(inst.symbol) == c:
            return inst.symbol
    if len(c) >= 6:
        return f"{c[:3]}/{c[3:]}"
    return symbol.upper()


def _td_key() -> str | None:
    return settings.twelve_data_api_key or settings.external_feed_api_key or None


async def _td_get(path: str, **params) -> dict:
    key = _td_key()
    if not key:
        raise RuntimeError("No external feed API key configured")
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(
            f"{TWELVE_DATA_BASE}{path}", params={**params, "apikey": key}
        )
        resp.raise_for_status()
        data = resp.json()
    if data.get("status") == "error" or ("code" in data and "values" not in data and "close" not in data):
        raise RuntimeError(f"Twelve Data: {data.get('message') or data.get('code')}")
    return data


async def list_instruments(db: AsyncSession) -> list[InstrumentOut]:
    try:
        result = await db.scalars(select(Instrument).where(Instrument.enabled.is_(True)))
        rows = list(result)
        if rows:
            return [InstrumentOut.model_validate(r) for r in rows]
    except Exception:
        pass
    return FALLBACK_INSTRUMENTS


async def get_instrument_by_symbol(db: AsyncSession, symbol: str) -> InstrumentOut | None:
    canon = _canonical(symbol)
    try:
        result = await db.scalars(select(Instrument).where(Instrument.enabled.is_(True)))
        for inst in result:
            if _compact(inst.symbol) == _compact(canon):
                return InstrumentOut.model_validate(inst)
    except Exception:
        pass
    return next((i for i in FALLBACK_INSTRUMENTS if _compact(i.symbol) == _compact(canon)), None)


async def get_candles(
    db: AsyncSession, instrument_id, timeframe: str, limit: int = 500, symbol: str | None = None
) -> list[CandleOut]:
    try:
        result = await db.scalars(
            select(MarketCandle)
            .where(MarketCandle.instrument_id == instrument_id, MarketCandle.timeframe == timeframe)
            .order_by(MarketCandle.open_time.desc())
            .limit(limit)
        )
        rows = list(result)
        if rows:
            return [
                CandleOut(
                    instrument_id=r.instrument_id,
                    timeframe=r.timeframe,
                    open_time=r.open_time,
                    open=float(r.open), high=float(r.high),
                    low=float(r.low), close=float(r.close),
                    tick_volume=r.tick_volume,
                )
                for r in reversed(rows)
            ]
    except Exception:
        pass

    # Fallback: live candles straight from Twelve Data (not persisted).
    if symbol and _td_key():
        interval = TD_INTERVALS.get(timeframe.upper())
        if interval:
            try:
                data = await _td_get(
                    "/time_series",
                    symbol=symbol,
                    interval=interval,
                    outputsize=min(limit, 5000),
                    timezone="UTC",
                    format="JSON",
                )
                return [
                    CandleOut(
                        instrument_id=instrument_id,
                        timeframe=timeframe.upper(),
                        open_time=datetime.fromisoformat(v["datetime"]).replace(tzinfo=None),
                        open=float(v["open"]), high=float(v["high"]),
                        low=float(v["low"]), close=float(v["close"]),
                        tick_volume=int(float(v.get("volume") or 0)),
                    )
                    for v in reversed(data.get("values", []))
                ]
            except Exception as exc:
                logger.warning(
                    "Twelve Data candle fallback failed for %s %s (%s)",
                    symbol,
                    timeframe,
                    type(exc).__name__,
                )
    return []


async def get_quote(symbol: str) -> QuoteOut:
    sym = _canonical(symbol)
    # 1) MT5 bridge (execution-specific prices)
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(
                f"{settings.mt5_bridge_url}/quote/{sym.replace('/', '')}",
                headers={"Authorization": f"Bearer {settings.mt5_bridge_token}"},
            )
            if resp.status_code == 200:
                data = resp.json()
                return QuoteOut(
                    symbol=sym,
                    bid=data.get("bid"), ask=data.get("ask"),
                    source="mt5",
                    timestamp=datetime.fromtimestamp(data["time"]) if data.get("time") else None,
                )
    except httpx.HTTPError:
        pass

    # 2) Independent feed (reference price)
    if _td_key():
        try:
            data = await _td_get("/quote", symbol=sym)
            price = float(data["close"])
            return QuoteOut(
                symbol=sym, bid=price, ask=price, source="twelve-data",
                timestamp=datetime.now(),
            )
        except Exception:
            pass

    return QuoteOut(symbol=sym, bid=None, ask=None, source="unavailable", timestamp=None)
