from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin, utcnow


# ---------------------------------------------------------------------------
# D. Meals & Food Scanning (7 tables)
# ---------------------------------------------------------------------------
class MealImage(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "meal_images"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    storage_key: Mapped[str] = mapped_column(String(500), unique=True, nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    width_px: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height_px: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sha256_hash: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    upload_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    exif_stripped: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Meal(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "meals"
    __table_args__ = (Index("ix_meals_user_eaten", "user_id", "eaten_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    meal_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    title: Mapped[str | None] = mapped_column(String(160), nullable=True)
    eaten_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)
    image_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("meal_images.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    latest_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)

    items: Mapped[list[MealItem]] = relationship(back_populates="meal", cascade="all, delete-orphan")


class MealItem(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "meal_items"

    meal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("meals.id", ondelete="CASCADE"), index=True, nullable=False
    )
    food_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("foods.id", ondelete="SET NULL"), nullable=True
    )
    recipe_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("recipes.id", ondelete="SET NULL"), nullable=True
    )
    custom_name: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity_g: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    serving_description: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_user_confirmed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    ai_confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    estimated_min_g: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    estimated_max_g: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    nutrients_json: Mapped[dict | None] = mapped_column(JSONType, default=dict, nullable=True)

    meal: Mapped[Meal] = relationship(back_populates="items")


class NutritionSnapshot(Base, UUIDPrimaryKeyMixin):
    """Immutable snapshot of calculated meal nutrition; unaffected by later food edits."""

    __tablename__ = "nutrition_snapshots"

    meal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("meals.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    snapshot_type: Mapped[str] = mapped_column(String(32), default="final", nullable=False)
    calories_kcal: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    carbs_g: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    protein_g: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    fat_g: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    saturated_fat_g: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    fiber_g: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    sugar_g: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    added_sugar_g: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    sodium_mg: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    missing_nutrients: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True)
    item_breakdown: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True)
    data_sources: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AIJob(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ai_jobs"
    __table_args__ = (Index("ix_ai_jobs_user_status", "user_id", "status"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    job_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    request_payload: Mapped[dict | None] = mapped_column(JSONType, default=dict, nullable=True)
    result_payload: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MealAnalysis(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "meal_analyses"

    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("ai_jobs.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    image_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("meal_images.id", ondelete="SET NULL"), nullable=True
    )
    meal_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("meals.id", ondelete="SET NULL"), nullable=True
    )
    model_used: Mapped[str | None] = mapped_column(String(160), nullable=True)
    raw_ai_output: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    structured_estimate: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    user_corrections: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    clarification_questions: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True)
    overall_confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MealFeedback(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "meal_feedback"

    meal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("meals.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    accuracy_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)
