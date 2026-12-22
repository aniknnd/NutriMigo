from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin, utcnow


# ---------------------------------------------------------------------------
# B. Health Information (6 tables)
# ---------------------------------------------------------------------------
class HealthCondition(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "health_conditions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    condition_code: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    severity: Mapped[str | None] = mapped_column(String(32), nullable=True)
    diagnosed_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class Medication(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "medications"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    dosage: Mapped[str | None] = mapped_column(String(80), nullable=True)
    frequency: Mapped[str | None] = mapped_column(String(80), nullable=True)
    purpose: Mapped[str | None] = mapped_column(String(160), nullable=True)
    started_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class Allergy(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "allergies"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    allergen: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(32), default="food", nullable=False)
    severity: Mapped[str] = mapped_column(String(32), default="moderate", nullable=False)
    reaction: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class HealthGoal(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "health_goals"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    goal_type: Mapped[str] = mapped_column(String(64), default="maintenance", nullable=False)
    target_calories_kcal: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    target_carbs_g: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    target_protein_g: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    target_fat_g: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    target_fiber_g: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    target_sugar_g: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    target_sodium_mg: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    target_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    target_waist_cm: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    clinician_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    metadata_json: Mapped[dict | None] = mapped_column(JSONType, default=dict, nullable=True)


class HealthRecord(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "health_records"
    __table_args__ = (
        Index("ix_health_records_user_type_time", "user_id", "record_type", "measured_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    record_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    value_numeric: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    secondary_value_numeric: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    context: Mapped[str | None] = mapped_column(String(64), nullable=True)
    measured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True, nullable=False
    )
    source: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSONType, default=dict, nullable=True)


class WeightLog(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "weight_logs"
    __table_args__ = (Index("ix_weight_logs_user_time", "user_id", "measured_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    weight_kg: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    waist_cm: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    body_fat_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    measured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True, nullable=False
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
