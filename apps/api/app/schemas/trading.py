import uuid
from datetime import datetime

from pydantic import BaseModel, Field, model_validator


class AccountConnect(BaseModel):
    platform: str  # mt4 | mt5
    broker_name: str | None = None
    account_reference: str | None = None
    environment: str = "demo"  # demo | live


class AccountOut(BaseModel):
    id: uuid.UUID
    platform: str
    broker_name: str | None
    account_reference: str | None
    environment: str
    connection_status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ExecutionSettingsIn(BaseModel):
    enabled: bool | None = None
    max_risk_percent: float | None = Field(default=None, ge=0.1, le=100)
    max_daily_loss_percent: float | None = Field(default=None, ge=0, le=100)
    max_open_positions: int | None = Field(default=None, ge=1, le=100)
    require_confirmation: bool | None = None

    @model_validator(mode="after")
    def reject_null_numeric_limits(self):
        for field in ("max_risk_percent", "max_daily_loss_percent", "max_open_positions"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class ExecutionSettingsOut(BaseModel):
    account_id: uuid.UUID
    enabled: bool
    max_risk_percent: float
    max_daily_loss_percent: float
    max_open_positions: int
    require_confirmation: bool

    model_config = {"from_attributes": True}


class OrderRequest(BaseModel):
    account_id: uuid.UUID
    instrument_id: uuid.UUID
    side: str  # BUY | SELL
    volume: float
    order_type: str = "market"
    prediction_id: uuid.UUID | None = None
    sl: float | None = None
    tp: float | None = None
    manual: bool = False  # user-initiated order; bypasses automation flags


class OrderOut(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID
    instrument_id: uuid.UUID | None
    symbol: str | None = None
    side: str
    volume: float
    order_type: str
    status: str
    broker_order_reference: str | None
    created_at: datetime

    model_config = {"from_attributes": True}
