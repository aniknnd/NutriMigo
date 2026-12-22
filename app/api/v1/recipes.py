from __future__ import annotations

import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.foods import load_food_nutrients_map
from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.exceptions import NotFoundError
from app.core.responses import ok
from app.database.session import get_db
from app.models.food import Recipe, RecipeIngredient, RecipeInstruction
from app.nutrition.calculator import calculate_recipe_nutrition

router = APIRouter(prefix="/recipes", tags=["Recipes"])


def _serialize_recipe(r: Recipe) -> dict:
    return {
        "id": str(r.id),
        "name": r.name,
        "description": r.description,
        "category": r.category,
        "region_code": r.region_code,
        "servings": r.servings,
        "prep_time_minutes": r.prep_time_minutes,
        "cook_time_minutes": r.cook_time_minutes,
        "dietary_tags": r.dietary_tags or [],
        "allergens": r.allergens or [],
        "is_verified": r.is_verified,
        "source": r.source,
    }


@router.get("")
async def list_recipes(
    request: Request,
    category: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Recipe)
    if category:
        stmt = stmt.where(Recipe.category == category)
    res = await db.execute(
        stmt.order_by(Recipe.name.asc()).offset((page - 1) * page_size).limit(page_size)
    )
    return ok(
        [_serialize_recipe(r) for r in res.scalars().all()],
        request_id=get_request_id(request),
    )


@router.get("/{recipe_id}")
async def get_recipe(
    recipe_id: uuid.UUID,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Recipe).where(Recipe.id == recipe_id))
    recipe = res.scalar_one_or_none()
    if recipe is None:
        raise NotFoundError("Recipe not found.")

    ing_res = await db.execute(
        select(RecipeIngredient).where(RecipeIngredient.recipe_id == recipe.id)
    )
    ingredients = ing_res.scalars().all()
    inst_res = await db.execute(
        select(RecipeInstruction)
        .where(RecipeInstruction.recipe_id == recipe.id)
        .order_by(RecipeInstruction.step_number.asc())
    )
    instructions = inst_res.scalars().all()

    calc_inputs: list[tuple[Decimal, dict[str, Decimal | None]]] = []
    ing_data = []
    for ing in ingredients:
        n_map, _ = await load_food_nutrients_map(db, ing.food_id)
        calc_inputs.append((ing.amount_g, n_map))
        ing_data.append(
            {
                "id": str(ing.id),
                "food_id": str(ing.food_id),
                "amount_g": float(ing.amount_g),
                "display_quantity": ing.display_quantity,
                "notes": ing.notes,
            }
        )

    data = _serialize_recipe(recipe)
    data["ingredients"] = ing_data
    data["instructions"] = [
        {"step_number": i.step_number, "instruction_text": i.instruction_text} for i in instructions
    ]
    if calc_inputs:
        data["nutrition"] = calculate_recipe_nutrition(calc_inputs, servings=recipe.servings)
    else:
        data["nutrition"] = None
    return ok(data, request_id=get_request_id(request))
