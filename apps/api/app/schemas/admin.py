import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class AdminUserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None
    role: str
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class AdminUserUpdate(BaseModel):
    role: Literal["user", "admin"] | None = None
    status: Literal["active", "suspended"] | None = None
    full_name: str | None = Field(default=None, max_length=150)


class ModelStatusIn(BaseModel):
    status: Literal["testing", "active", "retired"]


class ToggleIn(BaseModel):
    enabled: bool


class InstrumentIn(BaseModel):
    symbol: str = Field(min_length=3, max_length=30)
    base_currency: str | None = Field(default=None, max_length=10)
    quote_currency: str | None = Field(default=None, max_length=10)
    category: Literal["forex", "metal", "crypto", "index"] = "forex"


class InstrumentOut(BaseModel):
    id: uuid.UUID
    symbol: str
    base_currency: str | None
    quote_currency: str | None
    category: str
    enabled: bool

    model_config = {"from_attributes": True}


class DataSourceOut(BaseModel):
    id: uuid.UUID
    name: str
    provider_type: str
    enabled: bool
    configuration: dict
    created_at: datetime

    model_config = {"from_attributes": True}


class AdminAccountOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    user_email: str | None = None
    platform: str
    environment: str
    connection_status: str
    automation_enabled: bool
    max_open_positions: int | None = None
    created_at: datetime


class AuditLogOut(BaseModel):
    id: int
    user_id: uuid.UUID | None
    user_email: str | None = None
    action: str
    details: dict
    created_at: datetime
