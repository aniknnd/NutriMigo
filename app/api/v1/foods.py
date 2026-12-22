from __future__ import annotations

import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.exceptions import NotFoundError
from app.core.responses import ok
from app.database.session import get_db
from app.models.food import Food, FoodNutrient, NutrientDefinition

router = APIRouter(prefix="/foods", tags=["Foods"])


def _serialize_food(f: Food) -> dict:
    return {
        "id": str(f.id),
        "name": f.name,
        "category": f.category,
        "region_code": f.region_code,
        "brand": f.brand,
        "serving_basis_g": float(f.serving_basis_g),
        "default_serving_name": f.default_serving_name,
        "default_serving_g": float(f.default_serving_g) if f.default_serving_g is not None else None,
        "data_quality": f.data_quality,
        "is_verified": f.is_verified,
        "allergens": f.allergens or [],
        "dietary_tags": f.dietary_tags or [],
    }


async def load_food_nutrients_map(
    db: AsyncSession, food_id: uuid.UUID
) -> tuple[dict[str, Decimal | None], list[dict]]:
    res = await db.execute(
        select(FoodNutrient, NutrientDefinition)
        .join(NutrientDefinition, FoodNutrient.nutrient_id == NutrientDefinition.id)
        .where(FoodNutrient.food_id == food_id)
    )
    nutrient_map: dict[str, Decimal | None] = {}
    detailed: list[dict] = []
    for fn, nd in res.all():
        nutrient_map[nd.code] = fn.amount_per_100g
        detailed.append(
            {
                "code": nd.code,
                "name": nd.name,
                "amount_per_100g": float(fn.amount_per_100g),
                "unit": fn.unit,
                "provenance": fn.provenance,
            }
        )
    return nutrient_map, detailed


@router.get("")
async def list_foods(
    request: Request,
    category: str | None = None,
    region_code: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Food)
    if category:
        stmt = stmt.where(Food.category == category)
    if region_code:
        stmt = stmt.where(Food.region_code == region_code)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(
        stmt.order_by(Food.name.asc()).offset((page - 1) * page_size).limit(page_size)
    )
    return ok(
        [_serialize_food(f) for f in res.scalars().all()],
        request_id=get_request_id(request),
        meta_extra={"page": page, "page_size": page_size, "total": total},
    )


@router.get("/search")
async def search_foods(
    request: Request,
    q: str = Query(min_length=1, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    pattern = f"%{q.strip()}%"
    stmt = select(Food).where(or_(Food.name.ilike(pattern), Food.category.ilike(pattern)))
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    res = await db.execute(
        stmt.order_by(Food.name.asc()).offset((page - 1) * page_size).limit(page_size)
    )
    return ok(
        [_serialize_food(f) for f in res.scalars().all()],
        request_id=get_request_id(request),
        meta_extra={"query": q, "page": page, "page_size": page_size, "total": total},
    )


@router.get("/categories")
async def list_categories(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Food.category).distinct().order_by(Food.category.asc()))
    return ok(list(res.scalars().all()), request_id=get_request_id(request))


@router.get("/{food_id}")
async def get_food(
    food_id: uuid.UUID,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Food).where(Food.id == food_id))
    food = res.scalar_one_or_none()
    if food is None:
        raise NotFoundError("Food not found.")
    _, detailed = await load_food_nutrients_map(db, food.id)
    data = _serialize_food(food)
    data["nutrients"] = detailed
    return ok(data, request_id=get_request_id(request))


@router.get("/{food_id}/nutrients")
async def get_food_nutrients(
    food_id: uuid.UUID,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Food).where(Food.id == food_id))
    food = res.scalar_one_or_none()
    if food is None:
        raise NotFoundError("Food not found.")
    _, detailed = await load_food_nutrients_map(db, food.id)
    return ok(
        {"food_id": str(food.id), "serving_basis_g": float(food.serving_basis_g), "nutrients": detailed},
        request_id=get_request_id(request),
    )
