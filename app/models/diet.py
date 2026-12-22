from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin, utcnow


# ---------------------------------------------------------------------------
# E. Diet Planning (6 tables)
# ---------------------------------------------------------------------------
class DietPlan(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "diet_plans"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", index=True, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    target_summary: Mapped[dict | None] = mapped_column(JSONType, default=dict, nullable=True)
    applied_rule_ids: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True)
    generation_method: Mapped[str] = mapped_column(String(32), default="deterministic", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    items: Mapped[list[DietPlanItem]] = relationship(back_populates="plan", cascade="all, delete-orphan")


class DietPlanItem(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "diet_plan_items"

    plan_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("diet_plans.id", ondelete="CASCADE"), index=True, nullable=False
    )
    day_number: Mapped[int] = mapped_column(Integer, nullable=False)
    meal_type: Mapped[str] = mapped_column(String(32), nullable=False)
    food_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("foods.id", ondelete="SET NULL"), nullable=True
    )
    recipe_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("recipes.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    portion_g: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    nutrients_json: Mapped[dict | None] = mapped_column(JSONType, default=dict, nullable=True)
    ingredients_json: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True)

    plan: Mapped[DietPlan] = relationship(back_populates="items")


class DietPlanVersion(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "diet_plan_versions"

    plan_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("diet_plans.id", ondelete="CASCADE"), index=True, nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_json: Mapped[dict] = mapped_column(JSONType, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class DietPlanFeedback(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "diet_plan_feedback"

    plan_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("diet_plans.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    adherence_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)


class ShoppingList(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "shopping_lists"

    plan_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("diet_plans.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)

    items: Mapped[list[ShoppingListItem]] = relationship(back_populates="shopping_list", cascade="all, delete-orphan")


class ShoppingListItem(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "shopping_list_items"

    shopping_list_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("shopping_lists.id", ondelete="CASCADE"), index=True, nullable=False
    )
    food_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("foods.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="other", nullable=False)
    total_quantity_g: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    is_checked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    shopping_list: Mapped[ShoppingList] = relationship(back_populates="items")
