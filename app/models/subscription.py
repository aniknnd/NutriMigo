from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin, utcnow


# ---------------------------------------------------------------------------
# G. Subscriptions (5 tables)
# ---------------------------------------------------------------------------
class SubscriptionProduct(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "subscription_products"

    product_id: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    base_plan_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    tier: Mapped[str] = mapped_column(String(32), default="premium", nullable=False)
    billing_period: Mapped[str] = mapped_column(String(32), nullable=False)
    price_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    entitlements: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Subscription(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "subscriptions"

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    product_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(32), default="google_play", nullable=False)
    purchase_token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    order_id: Mapped[str | None] = mapped_column(String(160), index=True, nullable=True)
    status: Mapped[str] = mapped_column(String(64), default="pending", index=True, nullable=False)
    tier: Mapped[str] = mapped_column(String(32), default="free", nullable=False)
    auto_renewing: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    grace_period_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    canceled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    latest_raw_state: Mapped[dict | None] = mapped_column(JSONType, nullable=True)


class PurchaseEvent(Base, UUIDPrimaryKeyMixin):
    """Immutable financial/purchase audit record; survives user deletion."""

    __tablename__ = "purchase_events"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_purchase_events_idempotency"),)

    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), index=True, nullable=True)
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("subscriptions.id", ondelete="SET NULL"), index=True, nullable=True
    )
    provider: Mapped[str] = mapped_column(String(32), default="google_play", nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    purchase_token_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    amount_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False)
    payload_sanitized: Mapped[dict | None] = mapped_column(JSONType, default=dict, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class SubscriptionEvent(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "subscription_events"

    subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("subscriptions.id", ondelete="SET NULL"), index=True, nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    external_event_id: Mapped[str | None] = mapped_column(String(160), unique=True, nullable=True)
    previous_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    new_status: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[dict | None] = mapped_column(JSONType, default=dict, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class EntitlementHistory(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "entitlement_history"

    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), index=True, nullable=True)
    entitlement: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reason: Mapped[str] = mapped_column(String(160), nullable=False)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    effective_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
