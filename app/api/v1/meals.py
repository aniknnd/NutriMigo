from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.foods import load_food_nutrients_map
from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.exceptions import NotFoundError
from app.core.responses import ok
from app.database.session import get_db
from app.models.food import Food
from app.models.meal import Meal, MealFeedback, MealItem, NutritionSnapshot
from app.nutrition.calculator import (
    aggregate_nutrients,
    scale_nutrients_from_100g,
    serialize_nutrient_dict,
)
from app.schemas.nutrition import (
    MealCreateRequest,
    MealFeedbackRequest,
    MealItemInput,
    MealUpdateRequest,
)

router = APIRouter(prefix="/meals", tags=["Meal Diary"])


async def _recompute_meal_snapshot(
    db: AsyncSession, meal: Meal, snapshot_type: str = "final"
) -> NutritionSnapshot:
    items_res = await db.execute(select(MealItem).where(MealItem.meal_id == meal.id))
    items = items_res.scalars().all()
    scaled_list: list[dict[str, Decimal | None]] = []
    breakdown = []
    for it in items:
        n_dict: dict[str, Decimal | None] = {}
        if it.food_id is not None:
            per_100g, _ = await load_food_nutrients_map(db, it.food_id)
            n_dict, _ = scale_nutrients_from_100g(per_100g, it.quantity_g)
            it.nutrients_json = serialize_nutrient_dict(n_dict)
        elif it.nutrients_json:
            for k, v in it.nutrients_json.items():
                n_dict[k] = Decimal(str(v)) if v is not None else None
        scaled_list.append(n_dict)
        breakdown.append(
            {"item_id": str(it.id), "name": it.custom_name, "quantity_g": float(it.quantity_g)}
        )

    totals, missing = aggregate_nutrients(scaled_list) if scaled_list else ({}, [])
    snapshot = NutritionSnapshot(
        meal_id=meal.id,
        user_id=meal.user_id,
        snapshot_type=snapshot_type,
        calories_kcal=totals.get("calories_kcal"),
        carbs_g=totals.get("carbs_g"),
        protein_g=totals.get("protein_g"),
        fat_g=totals.get("fat_g"),
        saturated_fat_g=totals.get("saturated_fat_g"),
        fiber_g=totals.get("fiber_g"),
        sugar_g=totals.get("sugar_g"),
        added_sugar_g=totals.get("added_sugar_g"),
        sodium_mg=totals.get("sodium_mg"),
        missing_nutrients=missing,
        item_breakdown=breakdown,
        data_sources=["deterministic_meal_engine"],
    )
    db.add(snapshot)
    await db.flush()
    meal.latest_snapshot_id = snapshot.id
    return snapshot


async def _serialize_meal(db: AsyncSession, meal: Meal, include_items: bool = True) -> dict:
    data = {
        "id": str(meal.id),
        "meal_type": meal.meal_type,
        "title": meal.title,
        "eaten_at": meal.eaten_at.isoformat(),
        "source": meal.source,
        "image_id": str(meal.image_id) if meal.image_id else None,
        "notes": meal.notes,
        "latest_snapshot_id": str(meal.latest_snapshot_id) if meal.latest_snapshot_id else None,
    }
    if meal.latest_snapshot_id:
        s_res = await db.execute(
            select(NutritionSnapshot).where(NutritionSnapshot.id == meal.latest_snapshot_id)
        )
        s = s_res.scalar_one_or_none()
        if s:
            data["nutrition_totals"] = {
                "calories_kcal": float(s.calories_kcal) if s.calories_kcal is not None else None,
                "carbs_g": float(s.carbs_g) if s.carbs_g is not None else None,
                "protein_g": float(s.protein_g) if s.protein_g is not None else None,
                "fat_g": float(s.fat_g) if s.fat_g is not None else None,
                "saturated_fat_g": float(s.saturated_fat_g) if s.saturated_fat_g is not None else None,
                "fiber_g": float(s.fiber_g) if s.fiber_g is not None else None,
                "sugar_g": float(s.sugar_g) if s.sugar_g is not None else None,
                "sodium_mg": float(s.sodium_mg) if s.sodium_mg is not None else None,
            }
            data["missing_nutrients"] = s.missing_nutrients or []
    if include_items:
        it_res = await db.execute(select(MealItem).where(MealItem.meal_id == meal.id))
        data["items"] = [
            {
                "id": str(i.id),
                "food_id": str(i.food_id) if i.food_id else None,
                "recipe_id": str(i.recipe_id) if i.recipe_id else None,
                "custom_name": i.custom_name,
                "quantity_g": float(i.quantity_g),
                "serving_description": i.serving_description,
                "nutrients": i.nutrients_json or {},
            }
            for i in it_res.scalars().all()
        ]
    return data


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_meal(
    payload: MealCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    meal = Meal(
        user_id=auth.id,
        meal_type=payload.meal_type,
        title=payload.title,
        eaten_at=payload.eaten_at or datetime.now(UTC),
        source="manual",
        notes=payload.notes,
    )
    db.add(meal)
    await db.flush()

    for item in payload.items:
        n_json: dict = {}
        if item.food_id is not None:
            f_res = await db.execute(select(Food).where(Food.id == item.food_id))
            if f_res.scalar_one_or_none() is None:
                raise NotFoundError(f"Food not found: {item.food_id}")
        if item.nutrients_override:
            n_json = {k: float(v) if v is not None else None for k, v in item.nutrients_override.items()}
        db.add(
            MealItem(
                meal_id=meal.id,
                food_id=item.food_id,
                recipe_id=item.recipe_id,
                custom_name=item.custom_name,
                quantity_g=item.quantity_g,
                serving_description=item.serving_description,
                nutrients_json=n_json,
            )
        )

    await db.flush()
    await _recompute_meal_snapshot(db, meal, snapshot_type="initial")
    await db.commit()
    await db.refresh(meal)
    return ok(await _serialize_meal(db, meal), request_id=get_request_id(request), status_code=201)


@router.get("")
async def list_meals(
    request: Request,
    meal_type: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Meal).where(Meal.user_id == auth.id)
    if meal_type:
        stmt = stmt.where(Meal.meal_type == meal_type)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(
        stmt.order_by(Meal.eaten_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    meals = [await _serialize_meal(db, m, include_items=False) for m in res.scalars().all()]
    return ok(
        meals,
        request_id=get_request_id(request),
        meta_extra={"page": page, "page_size": page_size, "total": total},
    )


@router.get("/{meal_id}")
async def get_meal(
    meal_id: uuid.UUID,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Meal).where(Meal.id == meal_id, Meal.user_id == auth.id))
    meal = res.scalar_one_or_none()
    if meal is None:
        raise NotFoundError("Meal not found.")
    return ok(await _serialize_meal(db, meal), request_id=get_request_id(request))


@router.put("/{meal_id}")
async def update_meal(
    meal_id: uuid.UUID,
    payload: MealUpdateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Meal).where(Meal.id == meal_id, Meal.user_id == auth.id))
    meal = res.scalar_one_or_none()
    if meal is None:
        raise NotFoundError("Meal not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(meal, k, v)
    await db.commit()
    await db.refresh(meal)
    return ok(await _serialize_meal(db, meal), request_id=get_request_id(request))


@router.delete("/{meal_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_meal(
    meal_id: uuid.UUID,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Meal).where(Meal.id == meal_id, Meal.user_id == auth.id))
    meal = res.scalar_one_or_none()
    if meal is None:
        raise NotFoundError("Meal not found.")
    await db.delete(meal)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{meal_id}/items", status_code=status.HTTP_201_CREATED)
async def add_meal_item(
    meal_id: uuid.UUID,
    payload: MealItemInput,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Meal).where(Meal.id == meal_id, Meal.user_id == auth.id))
    meal = res.scalar_one_or_none()
    if meal is None:
        raise NotFoundError("Meal not found.")
    n_json = (
        {k: float(v) if v is not None else None for k, v in payload.nutrients_override.items()}
        if payload.nutrients_override
        else {}
    )
    item = MealItem(
        meal_id=meal.id,
        food_id=payload.food_id,
        recipe_id=payload.recipe_id,
        custom_name=payload.custom_name,
        quantity_g=payload.quantity_g,
        serving_description=payload.serving_description,
        nutrients_json=n_json,
    )
    db.add(item)
    await db.flush()
    await _recompute_meal_snapshot(db, meal, snapshot_type="recalculated")
    await db.commit()
    return ok(await _serialize_meal(db, meal), request_id=get_request_id(request), status_code=201)


@router.put("/{meal_id}/items/{item_id}")
async def update_meal_item(
    meal_id: uuid.UUID,
    item_id: uuid.UUID,
    payload: MealItemInput,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    m_res = await db.execute(select(Meal).where(Meal.id == meal_id, Meal.user_id == auth.id))
    meal = m_res.scalar_one_or_none()
    if meal is None:
        raise NotFoundError("Meal not found.")
    i_res = await db.execute(
        select(MealItem).where(MealItem.id == item_id, MealItem.meal_id == meal.id)
    )
    item = i_res.scalar_one_or_none()
    if item is None:
        raise NotFoundError("Meal item not found.")
    item.food_id = payload.food_id
    item.recipe_id = payload.recipe_id
    item.custom_name = payload.custom_name
    item.quantity_g = payload.quantity_g
    item.serving_description = payload.serving_description
    await _recompute_meal_snapshot(db, meal, snapshot_type="recalculated")
    await db.commit()
    return ok(await _serialize_meal(db, meal), request_id=get_request_id(request))


@router.delete("/{meal_id}/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_meal_item(
    meal_id: uuid.UUID,
    item_id: uuid.UUID,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    m_res = await db.execute(select(Meal).where(Meal.id == meal_id, Meal.user_id == auth.id))
    meal = m_res.scalar_one_or_none()
    if meal is None:
        raise NotFoundError("Meal not found.")
    i_res = await db.execute(
        select(MealItem).where(MealItem.id == item_id, MealItem.meal_id == meal.id)
    )
    item = i_res.scalar_one_or_none()
    if item is None:
        raise NotFoundError("Meal item not found.")
    await db.delete(item)
    await db.flush()
    await _recompute_meal_snapshot(db, meal, snapshot_type="recalculated")
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{meal_id}/recalculate")
async def recalculate_meal(
    meal_id: uuid.UUID,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Meal).where(Meal.id == meal_id, Meal.user_id == auth.id))
    meal = res.scalar_one_or_none()
    if meal is None:
        raise NotFoundError("Meal not found.")
    await _recompute_meal_snapshot(db, meal, snapshot_type="recalculated")
    await db.commit()
    return ok(await _serialize_meal(db, meal), request_id=get_request_id(request))


@router.post("/{meal_id}/feedback", status_code=status.HTTP_201_CREATED)
async def meal_feedback(
    meal_id: uuid.UUID,
    payload: MealFeedbackRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Meal).where(Meal.id == meal_id, Meal.user_id == auth.id))
    if res.scalar_one_or_none() is None:
        raise NotFoundError("Meal not found.")
    fb = MealFeedback(meal_id=meal_id, user_id=auth.id, **payload.model_dump())
    db.add(fb)
    await db.commit()
    return ok({"id": str(fb.id), "meal_id": str(meal_id)}, request_id=get_request_id(request), status_code=201)
