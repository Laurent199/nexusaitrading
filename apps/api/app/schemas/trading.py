import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator, model_validator


class AccountConnect(BaseModel):
    platform: str
    broker_name: str | None = None
    account_reference: str | None = None
    environment: str = "demo"  # demo | live
    hosting_mode: str = "self-hosted"  # self-hosted | hosted
    credentials: dict[str, str] = Field(default_factory=dict, max_length=12)

    @field_validator("platform")
    @classmethod
    def normalize_platform(cls, value: str) -> str:
        normalized = value.strip().lower().replace(" ", "").replace("_", "").replace("-", "")
        aliases = {
            "mt4": "mt4",
            "metatrader4": "mt4",
            "mt5": "mt5",
            "metatrader5": "mt5",
            "ctrader": "ctrader",
            "ibkr": "ibkr",
            "interactivebrokers": "ibkr",
            "oanda": "oanda",
            "ftmo": "ftmo",
        }
        if normalized not in aliases:
            raise ValueError("Unsupported platform. Choose MT4, MT5, FTMO, cTrader, IBKR or OANDA.")
        return aliases[normalized]

    @field_validator("hosting_mode")
    @classmethod
    def validate_hosting_mode(cls, value: str) -> str:
        normalized = value.strip().lower().replace("_", "-")
        if normalized not in {"self-hosted", "hosted"}:
            raise ValueError("hosting_mode must be self-hosted or hosted")
        return normalized

    @field_validator("credentials")
    @classmethod
    def validate_credentials(cls, value: dict[str, str]) -> dict[str, str]:
        if any(len(item) > 4096 for item in value.values()):
            raise ValueError("Credential values must be 4096 characters or fewer")
        return {key: item for key, item in value.items() if key and item}

    @model_validator(mode="after")
    def validate_hosted_mt5_credentials(self):
        if self.hosting_mode == "hosted":
            if self.platform not in {"mt5", "ftmo"}:
                raise ValueError("Hosted VPS execution is currently available only for MT5/FTMO accounts")
            missing = [
                key
                for key in ("account_number", "password", "server")
                if not self.credentials.get(key)
            ]
            if missing:
                raise ValueError(
                    "Hosted MT5 execution requires account_number, password and server credentials"
                )
        return self


class BridgeEndpointUpdate(BaseModel):
    bridge_url: str = Field(min_length=8, max_length=500)
    bridge_token: str | None = Field(default=None, max_length=512)


class AccountOut(BaseModel):
    id: uuid.UUID
    platform: str
    broker_name: str | None
    account_reference: str | None
    environment: str
    connection_status: str
    hosting_mode: str = "self-hosted"
    provisioning_status: str = "not_requested"
    provisioning_error: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ExecutionSettingsIn(BaseModel):
    enabled: bool | None = None
    max_risk_percent: float | None = Field(default=None, ge=0.1, le=100)
    max_daily_loss_percent: float | None = Field(default=None, ge=0, le=100)
    max_open_positions: int | None = Field(default=None, ge=1, le=100)
    require_confirmation: bool | None = None
    probability_threshold: float | None = Field(default=None, ge=0, le=100)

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
    probability_threshold: float

    model_config = {"from_attributes": True}


class OrderRequest(BaseModel):
    account_id: uuid.UUID
    platform: str | None = None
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
    error: str | None = None
    broker_order_reference: str | None
    created_at: datetime

    model_config = {"from_attributes": True}
