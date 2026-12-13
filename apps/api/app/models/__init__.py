import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str | None] = mapped_column(String(150))
    role: Mapped[str] = mapped_column(String(20), default="user")
    status: Mapped[str] = mapped_column(String(20), default="active")
    partner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("partners.id", ondelete="SET NULL")
    )
    referral_code: Mapped[str | None] = mapped_column(String(24), unique=True)
    referred_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


# Import submodules last so Base/User exist when they resolve `app.models`.
from app.models import ai, billing, market, trading  # noqa: E402, F401
from app.models.ai import AiModel, Prediction, PredictionResult  # noqa: E402, F401
from app.models.billing import (  # noqa: E402, F401
    Partner,
    Payment,
    PaymentAddress,
    SubscriptionPlan,
    UserSubscription,
)
from app.models.market import (  # noqa: E402, F401
    DataSource,
    Instrument,
    MarketCandle,
    Subscription,
)
from app.models.trading import (  # noqa: E402, F401
    AuditLog,
    ExecutionSetting,
    Order,
    RiskEvent,
    Trade,
    TradingAccount,
)
