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
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin


# ---------------------------------------------------------------------------
# C. Food & Nutrition (8 tables)
# ---------------------------------------------------------------------------
class FoodSource(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "food_sources"

    code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    attribution_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    license_info: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class NutrientDefinition(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "nutrient_definitions"

    code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    usda_nutrient_id: Mapped[int | None] = mapped_column(Integer, unique=True, nullable=True)
    category: Mapped[str] = mapped_column(String(64), default="macro", nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, default=100, nullable=False)


class Food(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "foods"
    __table_args__ = (
        Index("ix_foods_name_category", "name", "category"),
        UniqueConstraint("source_id", "external_id", name="uq_foods_source_external"),
    )

    source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("food_sources.id", ondelete="SET NULL"), nullable=True
    )
    external_id: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    region_code: Mapped[str | None] = mapped_column(String(16), index=True, nullable=True)
    brand: Mapped[str | None] = mapped_column(String(160), nullable=True)
    serving_basis_g: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=Decimal("100.00"), nullable=False)
    default_serving_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    default_serving_g: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    data_quality: Mapped[str] = mapped_column(String(32), default="curated", nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    allergens: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True)
    dietary_tags: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSONType, default=dict, nullable=True)

    nutrients: Mapped[list[FoodNutrient]] = relationship(back_populates="food", cascade="all, delete-orphan")
    aliases: Mapped[list[FoodAlias]] = relationship(back_populates="food", cascade="all, delete-orphan")


class FoodNutrient(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "food_nutrients"
    __table_args__ = (
        UniqueConstraint("food_id", "nutrient_id", name="uq_food_nutrients_food_nutrient"),
    )

    food_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("foods.id", ondelete="CASCADE"), index=True, nullable=False
    )
    nutrient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("nutrient_definitions.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    amount_per_100g: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    provenance: Mapped[str] = mapped_column(String(120), default="curated", nullable=False)

    food: Mapped[Food] = relationship(back_populates="nutrients")
    nutrient: Mapped[NutrientDefinition] = relationship()


class FoodAlias(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "food_aliases"

    food_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("foods.id", ondelete="CASCADE"), index=True, nullable=False
    )
    alias: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="en", nullable=False)

    food: Mapped[Food] = relationship(back_populates="aliases")


class Recipe(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "recipes"

    name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    category: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    region_code: Mapped[str | None] = mapped_column(String(16), index=True, nullable=True)
    servings: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    prep_time_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cook_time_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dietary_tags: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True)
    allergens: Mapped[list | None] = mapped_column(JSONType, default=list, nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source: Mapped[str] = mapped_column(String(120), default="curated", nullable=False)

    ingredients: Mapped[list[RecipeIngredient]] = relationship(back_populates="recipe", cascade="all, delete-orphan")
    instructions: Mapped[list[RecipeInstruction]] = relationship(back_populates="recipe", cascade="all, delete-orphan")


class RecipeIngredient(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "recipe_ingredients"

    recipe_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("recipes.id", ondelete="CASCADE"), index=True, nullable=False
    )
    food_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("foods.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    amount_g: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    display_quantity: Mapped[str | None] = mapped_column(String(80), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)

    recipe: Mapped[Recipe] = relationship(back_populates="ingredients")
    food: Mapped[Food] = relationship()


class RecipeInstruction(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "recipe_instructions"
    __table_args__ = (
        UniqueConstraint("recipe_id", "step_number", name="uq_recipe_instructions_step"),
    )

    recipe_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("recipes.id", ondelete="CASCADE"), index=True, nullable=False
    )
    step_number: Mapped[int] = mapped_column(Integer, nullable=False)
    instruction_text: Mapped[str] = mapped_column(Text, nullable=False)

    recipe: Mapped[Recipe] = relationship(back_populates="instructions")
