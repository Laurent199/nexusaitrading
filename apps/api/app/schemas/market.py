import uuid
from datetime import datetime

from pydantic import BaseModel


class InstrumentOut(BaseModel):
    id: uuid.UUID
    symbol: str
    base_currency: str | None
    quote_currency: str | None
    category: str
    enabled: bool

    model_config = {"from_attributes": True}


class CandleOut(BaseModel):
    instrument_id: uuid.UUID
    timeframe: str
    open_time: datetime
    open: float
    high: float
    low: float
    close: float
    tick_volume: int | None

    model_config = {"from_attributes": True}


class QuoteOut(BaseModel):
    symbol: str
    bid: float | None
    ask: float | None
    source: str
    timestamp: datetime | None
