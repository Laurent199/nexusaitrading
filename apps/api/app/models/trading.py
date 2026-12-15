import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, TimestampMixin


class TradingAccount(TimestampMixin, Base):
    __tablename__ = "trading_accounts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    platform: Mapped[str] = mapped_column(String(24))
    broker_name: Mapped[str | None] = mapped_column(String(100))
    account_reference: Mapped[str | None] = mapped_column(String(100))
    webhook_token: Mapped[str | None] = mapped_column(String(128), unique=True)
    broker_credentials_encrypted: Mapped[str | None] = mapped_column(Text)
    environment: Mapped[str] = mapped_column(String(20), default="demo")
    connection_status: Mapped[str] = mapped_column(String(20), default="disconnected")
    hosting_mode: Mapped[str] = mapped_column(String(20), default="self-hosted")
    provisioning_status: Mapped[str] = mapped_column(String(20), default="not_requested")
    provisioning_error: Mapped[str | None] = mapped_column(Text)
    provisioned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_ea_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ea_info: Mapped[dict | None] = mapped_column(JSONB)


class ExecutionSetting(Base):
    __tablename__ = "execution_settings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("trading_accounts.id"), unique=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    max_risk_percent: Mapped[float] = mapped_column(Numeric(6, 3), default=0.5)
    max_daily_loss_percent: Mapped[float] = mapped_column(Numeric(6, 3), default=2.0)
    max_open_positions: Mapped[int] = mapped_column(Integer, default=3)
    require_confirmation: Mapped[bool] = mapped_column(Boolean, default=True)
    probability_threshold: Mapped[float] = mapped_column(Numeric(5, 2), default=75.0)  # Min score for auto-execution
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("trading_accounts.id"))
    prediction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("predictions.id")
    )
    instrument_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("instruments.id")
    )
    side: Mapped[str] = mapped_column(String(10))
    volume: Mapped[float] = mapped_column(Numeric(12, 4))
    order_type: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    stop_loss: Mapped[float | None] = mapped_column(Numeric(20, 10))
    take_profit: Mapped[float | None] = mapped_column(Numeric(20, 10))
    broker_order_reference: Mapped[str | None] = mapped_column(String(100))
    idempotency_key: Mapped[str | None] = mapped_column(String(100))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Trade(Base):
    __tablename__ = "trades"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), unique=True
    )
    entry_price: Mapped[float | None] = mapped_column(Numeric(20, 10))
    exit_price: Mapped[float | None] = mapped_column(Numeric(20, 10))
    stop_loss: Mapped[float | None] = mapped_column(Numeric(20, 10))
    take_profit: Mapped[float | None] = mapped_column(Numeric(20, 10))
    profit_loss: Mapped[float | None] = mapped_column(Numeric(18, 4))
    profit_amount: Mapped[float | None] = mapped_column(Numeric(18, 4))  # Absolute profit for winning trades
    loss_amount: Mapped[float | None] = mapped_column(Numeric(18, 4))  # Absolute loss for losing trades
    commission: Mapped[float | None] = mapped_column(Numeric(18, 4))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EaCommand(Base):
    """Queued command for an on-terminal Expert Advisor (MT4 pull-model)."""

    __tablename__ = "ea_commands"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("trading_accounts.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(String(10))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    result: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RiskEvent(TimestampMixin, Base):
    __tablename__ = "risk_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("trading_accounts.id")
    )
    event_type: Mapped[str] = mapped_column(String(50))
    reason: Mapped[str | None] = mapped_column(Text)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(100))
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
