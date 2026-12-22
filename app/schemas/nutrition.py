from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class FoodCalculateItem(BaseModel):
    food_id: uuid.UUID | None = None
    weight_g: Decimal = Field(gt=0, le=10000)
    custom_nutrients_per_100g: dict[str, Decimal | None] | None = None


class NutritionCalculateRequest(BaseModel):
    items: list[FoodCalculateItem] = Field(min_length=1, max_length=100)


class FoodCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    category: str = Field(min_length=1, max_length=100)
    region_code: str | None = Field(default=None, max_length=16)
    brand: str | None = Field(default=None, max_length=160)
    default_serving_name: str | None = Field(default=None, max_length=80)
    default_serving_g: Decimal | None = Field(default=None, gt=0)
    allergens: list[str] = Field(default_factory=list)
    dietary_tags: list[str] = Field(default_factory=list)
    nutrients_per_100g: dict[str, Decimal] = Field(default_factory=dict)


class FoodImportRequest(BaseModel):
    source: str = Field(default="usda_fdc", pattern="^(usda_fdc|manual_batch)$")
    fdc_ids: list[int] = Field(default_factory=list)
    foods: list[FoodCreateRequest] = Field(default_factory=list)


class RecipeIngredientInput(BaseModel):
    food_id: uuid.UUID
    amount_g: Decimal = Field(gt=0, le=20000)
    display_quantity: str | None = None
    notes: str | None = None


class RecipeCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    category: str = Field(min_length=1, max_length=64)
    region_code: str | None = None
    servings: int = Field(default=1, ge=1, le=50)
    prep_time_minutes: int | None = Field(default=None, ge=0)
    cook_time_minutes: int | None = Field(default=None, ge=0)
    dietary_tags: list[str] = Field(default_factory=list)
    allergens: list[str] = Field(default_factory=list)
    ingredients: list[RecipeIngredientInput] = Field(default_factory=list)
    instructions: list[str] = Field(default_factory=list)


class MealItemInput(BaseModel):
    food_id: uuid.UUID | None = None
    recipe_id: uuid.UUID | None = None
    custom_name: str = Field(min_length=1, max_length=255)
    quantity_g: Decimal = Field(gt=0, le=10000)
    serving_description: str | None = None
    nutrients_override: dict[str, Decimal | None] | None = None


class MealCreateRequest(BaseModel):
    meal_type: str = Field(pattern="^(breakfast|lunch|dinner|snack|custom)$")
    title: str | None = Field(default=None, max_length=160)
    eaten_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=1000)
    items: list[MealItemInput] = Field(default_factory=list)


class MealUpdateRequest(BaseModel):
    meal_type: str | None = Field(default=None, pattern="^(breakfast|lunch|dinner|snack|custom)$")
    title: str | None = Field(default=None, max_length=160)
    eaten_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=1000)


class MealFeedbackRequest(BaseModel):
    rating: int | None = Field(default=None, ge=1, le=5)
    accuracy_rating: int | None = Field(default=None, ge=1, le=5)
    comments: str | None = Field(default=None, max_length=1000)


class DietGenerateRequest(BaseModel):
    start_date: date | None = None
    days: int = Field(default=7, ge=1, le=14)
    budget_tier: str | None = Field(default=None, pattern="^(low|moderate|flexible)$")
    region_code: str | None = Field(default=None, max_length=16)
    use_ai_descriptions: bool = False


class DietPlanUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=1000)
    status: str | None = Field(default=None, pattern="^(active|archived|paused)$")


class DietItemReplaceRequest(BaseModel):
    food_id: uuid.UUID | None = None
    recipe_id: uuid.UUID | None = None
    portion_g: Decimal | None = Field(default=None, gt=0, le=5000)
    title: str | None = None


class DietFeedbackRequest(BaseModel):
    rating: int | None = Field(default=None, ge=1, le=5)
    adherence_score: int | None = Field(default=None, ge=1, le=10)
    comments: str | None = Field(default=None, max_length=1000)
