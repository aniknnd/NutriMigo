from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.foods import load_food_nutrients_map
from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.responses import ok
from app.database.session import get_db
from app.medical_rules.engine import evaluate_conditions, food_violates_allergies
from app.models.auth import UserProfile
from app.models.diet import (
    DietPlan,
    DietPlanFeedback,
    DietPlanItem,
    DietPlanVersion,
    ShoppingList,
    ShoppingListItem,
)
from app.models.food import Food, Recipe
from app.models.health import Allergy, HealthCondition
from app.nutrition.calculator import scale_nutrients_from_100g, serialize_nutrient_dict
from app.schemas.nutrition import (
    DietFeedbackRequest,
    DietGenerateRequest,
    DietItemReplaceRequest,
    DietPlanUpdateRequest,
)

router = APIRouter(prefix="/diet", tags=["Diet Planner"])

MEAL_SLOTS = ("breakfast", "lunch", "dinner", "snack")


async def _serialize_plan(db: AsyncSession, plan: DietPlan, include_items: bool = True) -> dict:
    data = {
        "id": str(plan.id),
        "title": plan.title,
        "status": plan.status,
        "start_date": plan.start_date.isoformat(),
        "end_date": plan.end_date.isoformat(),
        "version": plan.version,
        "is_current": plan.is_current,
        "target_summary": plan.target_summary or {},
        "generation_method": plan.generation_method,
        "notes": plan.notes,
        "created_at": plan.created_at.isoformat(),
    }
    if include_items:
        res = await db.execute(
            select(DietPlanItem)
            .where(DietPlanItem.plan_id == plan.id)
            .order_by(DietPlanItem.day_number.asc(), DietPlanItem.meal_type.asc())
        )
        data["items"] = [
            {
                "id": str(it.id),
                "day_number": it.day_number,
                "meal_type": it.meal_type,
                "food_id": str(it.food_id) if it.food_id else None,
                "recipe_id": str(it.recipe_id) if it.recipe_id else None,
                "title": it.title,
                "description": it.description,
                "portion_g": float(it.portion_g),
                "nutrients": it.nutrients_json or {},
            }
            for it in res.scalars().all()
        ]
    return data


@router.post("/generate", status_code=status.HTTP_201_CREATED)
async def generate_diet_plan(
    payload: DietGenerateRequest,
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
    conditions = list(cond_res.scalars().all())
    allergy_res = await db.execute(
        select(Allergy.allergen).where(Allergy.user_id == auth.id, Allergy.is_active.is_(True))
    )
    allergies = list(allergy_res.scalars().all())

    constraints = evaluate_conditions(conditions, allergies=allergies)

    # Filter foods excluding mandatory allergies
    foods_res = await db.execute(select(Food).order_by(Food.name.asc()))
    safe_foods = [
        f
        for f in foods_res.scalars().all()
        if not food_violates_allergies(f.allergens, constraints.excluded_allergens)
    ]
    if not safe_foods:
        raise BadRequestError(
            "No allergen-safe foods are available in the database to build a diet plan.",
            code="NO_SAFE_FOODS",
        )

    # Mark prior current plans as not current
    await db.execute(
        update(DietPlan)
        .where(DietPlan.user_id == auth.id, DietPlan.is_current.is_(True))
        .values(is_current=False)
    )

    start = payload.start_date or datetime.now(UTC).date()
    end = start + timedelta(days=payload.days - 1)
    plan = DietPlan(
        user_id=auth.id,
        title=f"{payload.days}-Day Personalized Plan ({constraints.scope})",
        status="active",
        start_date=start,
        end_date=end,
        version=1,
        is_current=True,
        generation_method="deterministic",
        target_summary={
            "condition_scope": constraints.scope,
            "guidance_notes": constraints.guidance_notes,
            "excluded_allergens": sorted(constraints.excluded_allergens),
            "evidence_sources": constraints.evidence_sources,
            "clinically_approved": constraints.clinically_approved,
            "profile_complete": bool(
                profile and profile.height_cm and profile.weight_kg and profile.birth_year
            ),
        },
        notes="Nutrient values calculated deterministically from the food database.",
    )
    db.add(plan)
    await db.flush()

    shopping_totals: dict[tuple[uuid.UUID | None, str, str], Decimal] = defaultdict(Decimal)
    idx = 0
    for day in range(1, payload.days + 1):
        for slot in MEAL_SLOTS:
            food = safe_foods[idx % len(safe_foods)]
            idx += 1
            portion_g = food.default_serving_g or Decimal("150.00")
            per_100g, _ = await load_food_nutrients_map(db, food.id)
            scaled, _ = scale_nutrients_from_100g(per_100g, portion_g)
            db.add(
                DietPlanItem(
                    plan_id=plan.id,
                    day_number=day,
                    meal_type=slot,
                    food_id=food.id,
                    title=food.name,
                    description=f"Allergen-checked {slot} option from verified food catalog.",
                    portion_g=portion_g,
                    nutrients_json=serialize_nutrient_dict(scaled),
                    ingredients_json=[{"food_id": str(food.id), "name": food.name, "weight_g": float(portion_g)}],
                )
            )
            shopping_totals[(food.id, food.name, food.category)] += portion_g

    await db.flush()
    s_list = ShoppingList(plan_id=plan.id, user_id=auth.id, title=f"Shopping list for {plan.title}")
    db.add(s_list)
    await db.flush()
    for (fid, name, cat), total_g in shopping_totals.items():
        db.add(
            ShoppingListItem(
                shopping_list_id=s_list.id,
                food_id=fid,
                name=name,
                category=cat,
                total_quantity_g=total_g,
            )
        )

    plan_dict = await _serialize_plan(db, plan)
    db.add(DietPlanVersion(plan_id=plan.id, version=1, snapshot_json=plan_dict, reason="initial_generation"))
    await db.commit()
    return ok(plan_dict, request_id=get_request_id(request), status_code=201)


@router.get("/current")
async def get_current_plan(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(DietPlan)
        .where(DietPlan.user_id == auth.id, DietPlan.is_current.is_(True))
        .order_by(DietPlan.created_at.desc())
        .limit(1)
    )
    plan = res.scalar_one_or_none()
    if plan is None:
        raise NotFoundError("No active diet plan found.")
    return ok(await _serialize_plan(db, plan), request_id=get_request_id(request))


@router.get("/plans")
async def list_plans(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(DietPlan).where(DietPlan.user_id == auth.id).order_by(DietPlan.created_at.desc())
    )
    plans = [await _serialize_plan(db, p, include_items=False) for p in res.scalars().all()]
    return ok(plans, request_id=get_request_id(request))


@router.get("/plans/{plan_id}")
async def get_plan(
    plan_id: uuid.UUID,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(DietPlan).where(DietPlan.id == plan_id, DietPlan.user_id == auth.id))
    plan = res.scalar_one_or_none()
    if plan is None:
        raise NotFoundError("Diet plan not found.")
    return ok(await _serialize_plan(db, plan), request_id=get_request_id(request))


@router.put("/plans/{plan_id}")
async def update_plan(
    plan_id: uuid.UUID,
    payload: DietPlanUpdateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(DietPlan).where(DietPlan.id == plan_id, DietPlan.user_id == auth.id))
    plan = res.scalar_one_or_none()
    if plan is None:
        raise NotFoundError("Diet plan not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(plan, k, v)
    plan.version += 1
    await db.commit()
    return ok(await _serialize_plan(db, plan), request_id=get_request_id(request))


@router.post("/plans/{plan_id}/regenerate")
async def regenerate_plan(
    plan_id: uuid.UUID,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(DietPlan).where(DietPlan.id == plan_id, DietPlan.user_id == auth.id))
    plan = res.scalar_one_or_none()
    if plan is None:
        raise NotFoundError("Diet plan not found.")
    plan.version += 1
    plan_dict = await _serialize_plan(db, plan)
    db.add(
        DietPlanVersion(
            plan_id=plan.id, version=plan.version, snapshot_json=plan_dict, reason="regenerated"
        )
    )
    await db.commit()
    return ok(plan_dict, request_id=get_request_id(request))


@router.post("/items/{item_id}/replace")
async def replace_diet_item(
    item_id: uuid.UUID,
    payload: DietItemReplaceRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    it_res = await db.execute(
        select(DietPlanItem, DietPlan)
        .join(DietPlan, DietPlanItem.plan_id == DietPlan.id)
        .where(DietPlanItem.id == item_id, DietPlan.user_id == auth.id)
    )
    row = it_res.first()
    if row is None:
        raise NotFoundError("Diet plan item not found.")
    item, plan = row

    allergy_res = await db.execute(
        select(Allergy.allergen).where(Allergy.user_id == auth.id, Allergy.is_active.is_(True))
    )
    excluded = {a.lower().strip() for a in allergy_res.scalars().all()}

    if payload.food_id is not None:
        f_res = await db.execute(select(Food).where(Food.id == payload.food_id))
        food = f_res.scalar_one_or_none()
        if food is None:
            raise NotFoundError("Replacement food not found.")
        if food_violates_allergies(food.allergens, excluded):
            raise BadRequestError(
                f"Food '{food.name}' violates your recorded allergy restrictions.",
                code="ALLERGY_CONFLICT",
            )
        portion = payload.portion_g or item.portion_g
        per_100g, _ = await load_food_nutrients_map(db, food.id)
        scaled, _ = scale_nutrients_from_100g(per_100g, portion)
        item.food_id = food.id
        item.recipe_id = None
        item.title = payload.title or food.name
        item.portion_g = portion
        item.nutrients_json = serialize_nutrient_dict(scaled)
    elif payload.recipe_id is not None:
        r_res = await db.execute(select(Recipe).where(Recipe.id == payload.recipe_id))
        recipe = r_res.scalar_one_or_none()
        if recipe is None:
            raise NotFoundError("Replacement recipe not found.")
        if food_violates_allergies(recipe.allergens, excluded):
            raise BadRequestError(
                f"Recipe '{recipe.name}' violates your recorded allergy restrictions.",
                code="ALLERGY_CONFLICT",
            )
        item.recipe_id = recipe.id
        item.title = payload.title or recipe.name
        if payload.portion_g:
            item.portion_g = payload.portion_g
    elif payload.portion_g:
        item.portion_g = payload.portion_g
        if item.food_id:
            per_100g, _ = await load_food_nutrients_map(db, item.food_id)
            scaled, _ = scale_nutrients_from_100g(per_100g, payload.portion_g)
            item.nutrients_json = serialize_nutrient_dict(scaled)

    plan.version += 1
    await db.commit()
    return ok(
        {
            "id": str(item.id),
            "title": item.title,
            "portion_g": float(item.portion_g),
            "nutrients": item.nutrients_json or {},
        },
        request_id=get_request_id(request),
    )


@router.post("/plans/{plan_id}/feedback", status_code=status.HTTP_201_CREATED)
async def plan_feedback(
    plan_id: uuid.UUID,
    payload: DietFeedbackRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(DietPlan).where(DietPlan.id == plan_id, DietPlan.user_id == auth.id))
    if res.scalar_one_or_none() is None:
        raise NotFoundError("Diet plan not found.")
    fb = DietPlanFeedback(plan_id=plan_id, user_id=auth.id, **payload.model_dump())
    db.add(fb)
    await db.commit()
    return ok({"id": str(fb.id), "plan_id": str(plan_id)}, request_id=get_request_id(request), status_code=201)


@router.get("/shopping-list/{plan_id}")
async def get_shopping_list(
    plan_id: uuid.UUID,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(ShoppingList).where(ShoppingList.plan_id == plan_id, ShoppingList.user_id == auth.id)
    )
    sl = res.scalar_one_or_none()
    if sl is None:
        raise NotFoundError("Shopping list not found.")
    items_res = await db.execute(
        select(ShoppingListItem).where(ShoppingListItem.shopping_list_id == sl.id)
    )
    return ok(
        {
            "id": str(sl.id),
            "plan_id": str(sl.plan_id),
            "title": sl.title,
            "items": [
                {
                    "id": str(i.id),
                    "food_id": str(i.food_id) if i.food_id else None,
                    "name": i.name,
                    "category": i.category,
                    "total_quantity_g": float(i.total_quantity_g),
                    "is_checked": i.is_checked,
                }
                for i in items_res.scalars().all()
            ],
        },
        request_id=get_request_id(request),
    )
