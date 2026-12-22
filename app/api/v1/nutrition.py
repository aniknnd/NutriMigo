from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.foods import load_food_nutrients_map
from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.exceptions import NotFoundError
from app.core.responses import ok
from app.database.session import get_db
from app.models.auth import UserProfile
from app.models.food import Food
from app.models.health import HealthCondition, HealthGoal
from app.models.meal import Meal, NutritionSnapshot
from app.nutrition.calculator import (
    aggregate_nutrients,
    scale_nutrients_from_100g,
    serialize_nutrient_dict,
)
from app.nutrition.targets import compute_daily_targets
from app.schemas.nutrition import NutritionCalculateRequest

router = APIRouter(prefix="/nutrition", tags=["Nutrition"])


@router.post("/calculate")
async def calculate_nutrition(
    payload: NutritionCalculateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    item_outputs = []
    scaled_list: list[dict[str, Decimal | None]] = []

    for item in payload.items:
        if item.food_id is not None:
            food_res = await db.execute(select(Food).where(Food.id == item.food_id))
            food = food_res.scalar_one_or_none()
            if food is None:
                raise NotFoundError(f"Food not found: {item.food_id}")
            per_100g, _ = await load_food_nutrients_map(db, food.id)
            source = food.data_quality
            name = food.name
        else:
            per_100g = item.custom_nutrients_per_100g or {}
            source = "user_provided"
            name = "Custom food"

        scaled, missing = scale_nutrients_from_100g(per_100g, item.weight_g)
        scaled_list.append(scaled)
        item_outputs.append(
            {
                "food_id": str(item.food_id) if item.food_id else None,
                "name": name,
                "weight_g": float(item.weight_g),
                "source": source,
                "nutrients": serialize_nutrient_dict(scaled),
                "missing_nutrients": missing,
            }
        )

    totals, missing_total = aggregate_nutrients(scaled_list)
    return ok(
        {
            "totals": serialize_nutrient_dict(totals),
            "missing_or_partial_nutrients": missing_total,
            "items": item_outputs,
            "calculation_engine": "deterministic_python_v1",
        },
        request_id=get_request_id(request),
    )


@router.get("/daily-summary")
async def daily_summary(
    request: Request,
    target_date: date | None = Query(default=None, alias="date"),
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    day = target_date or datetime.now(UTC).date()
    start = datetime.combine(day, time.min, tzinfo=UTC)
    end = start + timedelta(days=1)

    meals_res = await db.execute(
        select(Meal).where(Meal.user_id == auth.id, Meal.eaten_at >= start, Meal.eaten_at < end)
    )
    meals = meals_res.scalars().all()
    snapshot_ids = [m.latest_snapshot_id for m in meals if m.latest_snapshot_id is not None]

    snap_dicts: list[dict[str, Decimal | None]] = []
    if snapshot_ids:
        snaps_res = await db.execute(
            select(NutritionSnapshot).where(NutritionSnapshot.id.in_(snapshot_ids))
        )
        for s in snaps_res.scalars().all():
            snap_dicts.append(
                {
                    "calories_kcal": s.calories_kcal,
                    "carbs_g": s.carbs_g,
                    "protein_g": s.protein_g,
                    "fat_g": s.fat_g,
                    "saturated_fat_g": s.saturated_fat_g,
                    "fiber_g": s.fiber_g,
                    "sugar_g": s.sugar_g,
                    "added_sugar_g": s.added_sugar_g,
                    "sodium_mg": s.sodium_mg,
                }
            )

    if snap_dicts:
        totals, missing = aggregate_nutrients(snap_dicts)
    else:
        totals = {}
        missing = []

    return ok(
        {
            "date": day.isoformat(),
            "meal_count": len(meals),
            "totals": serialize_nutrient_dict(totals),
            "missing_or_partial_nutrients": missing,
            "data_completeness": "partial" if len(meals) < 3 else "logged_3_plus_meals",
        },
        request_id=get_request_id(request),
    )


@router.get("/targets")
async def nutrition_targets(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    profile_res = await db.execute(select(UserProfile).where(UserProfile.user_id == auth.id))
    profile = profile_res.scalar_one_or_none()
    cond_res = await db.execute(
        select(HealthCondition.condition_code).where(
            HealthCondition.user_id == auth.id, HealthCondition.is_active.is_(True)
        )
    )
    condition_codes = list(cond_res.scalars().all())
    goal_res = await db.execute(select(HealthGoal).where(HealthGoal.user_id == auth.id))
    goal = goal_res.scalar_one_or_none()

    result = compute_daily_targets(
        birth_year=profile.birth_year if profile else None,
        sex=profile.sex if profile else None,
        height_cm=profile.height_cm if profile else None,
        weight_kg=profile.weight_kg if profile else None,
        activity_level=profile.activity_level if profile else None,
        condition_codes=condition_codes,
        goal_type=goal.goal_type if goal else "maintenance",
    )
    return ok(result, request_id=get_request_id(request))
