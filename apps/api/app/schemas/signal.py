import uuid
from datetime import datetime

from pydantic import BaseModel


class SignalOut(BaseModel):
    id: uuid.UUID
    instrument_id: uuid.UUID
    symbol: str | None = None
    timeframe: str
    direction: str
    probability_up: float | None
    probability_down: float | None
    entry_reference: float | None
    target_price: float | None
    stop_loss: float | None
    take_profit: float | None
    generated_at: datetime
    target_time: datetime
    status: str

    model_config = {"from_attributes": True}


class AnalysisOut(BaseModel):
    symbol: str
    timeframe: str
    direction: str
    summary: str
    indicators: dict
    signal: SignalOut | None = None
