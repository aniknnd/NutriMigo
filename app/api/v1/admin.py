from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import login as authenticate_admin
from app.core.config import get_settings
from app.core.dependencies import AuthenticatedUser, get_request_id, require_permission
from app.core.exceptions import IntegrationNotConfiguredError, NotFoundError, UnauthorizedError
from app.core.permissions import Permission, Role
from app.core.rate_limiter import check_rate_limit
from app.core.responses import ok
from app.database.session import get_db
from app.models.ai import AIPromptVersion, AIProviderLog, AIUsageLog
from app.models.auth import AuditLog, User, UserRole
from app.models.food import (
    Food,
    FoodNutrient,
    NutrientDefinition,
    Recipe,
    RecipeIngredient,
    RecipeInstruction,
)
from app.models.subscription import PurchaseEvent, Subscription
from app.models.system import NutritionRule, RuleReview
from app.nutrition.data_sources import USDAFoodDataClient
from app.schemas.auth import LoginRequest
from app.schemas.nutrition import FoodCreateRequest, FoodImportRequest, RecipeCreateRequest
from app.services.audit import record_audit

router = APIRouter(prefix="/admin", tags=["Admin"])


class UserStatusUpdateRequest(BaseModel):
    status: str = Field(pattern="^(active|suspended|disabled)$")
    is_active: bool = True


class NutritionRuleCreateRequest(BaseModel):
    rule_code: str = Field(min_length=2, max_length=80)
    condition_scope: str = Field(
        pattern="^(type2_diabetes|prediabetes|masld|diabetes_masld_combined|allergies|general_safety)$"
    )
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(min_length=5)
    rule_definition: dict
    evidence_source: str = Field(min_length=3, max_length=255)
    evidence_version: str | None = None
    publication_date: date | None = None


class RuleReviewNoteRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=1000)


class PromptCreateRequest(BaseModel):
    prompt_key: str = Field(min_length=2, max_length=120)
    version: str = Field(min_length=1, max_length=32)
    system_prompt: str = Field(min_length=5)
    description: str | None = None
    is_active: bool = True


class DashboardLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=128)


def _serialize_rule(r: NutritionRule) -> dict:
    return {
        "id": str(r.id),
        "rule_code": r.rule_code,
        "version": r.version,
        "condition_scope": r.condition_scope,
        "title": r.title,
        "description": r.description,
        "rule_definition": r.rule_definition,
        "status": r.status,
        "evidence_source": r.evidence_source,
        "evidence_version": r.evidence_version,
        "publication_date": r.publication_date.isoformat() if r.publication_date else None,
        "review_date": r.review_date.isoformat() if r.review_date else None,
        "clinically_approved": r.clinically_approved,
        "is_active": r.is_active,
    }


@router.post("/dashboard/login")
async def dashboard_login(
    payload: DashboardLoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    ip = request.client.host if request.client else "unknown"
    check_rate_limit(
        f"auth:admin-dashboard-login:{ip}",
        settings.auth_rate_limit_per_minute,
    )
    if payload.username.strip().casefold() != settings.admin_username.strip().casefold():
        raise UnauthorizedError("Invalid admin credentials.", code="INVALID_CREDENTIALS")

    email = settings.resolved_admin_email
    user = (
        await db.execute(select(User).where(User.email == email))
    ).scalar_one_or_none()
    if user is None or not user.is_active or user.status != "active":
        raise UnauthorizedError("Invalid admin credentials.", code="INVALID_CREDENTIALS")
    roles = (
        await db.execute(select(UserRole.role).where(UserRole.user_id == user.id))
    ).scalars().all()
    if Role.SUPER_ADMIN.value not in roles:
        raise UnauthorizedError("Invalid admin credentials.", code="INVALID_CREDENTIALS")

    return await authenticate_admin(
        LoginRequest(email=email, password=payload.password),
        request,
        db,
    )


# ---------------- Users ----------------
@router.get("/users")
async def admin_list_users(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_USERS_READ)),
    db: AsyncSession = Depends(get_db),
):
    total = (await db.execute(select(func.count(User.id)))).scalar_one()
    res = await db.execute(
        select(User).order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    items = [
        {
            "id": str(u.id),
            "email": u.email,
            "is_active": u.is_active,
            "is_email_verified": u.is_email_verified,
            "status": u.status,
            "created_at": u.created_at.isoformat(),
        }
        for u in res.scalars().all()
    ]
    return ok(items, request_id=get_request_id(request), meta_extra={"total": total})


@router.get("/users/{user_id}")
async def admin_get_user(
    user_id: uuid.UUID,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_USERS_READ)),
    db: AsyncSession = Depends(get_db),
):
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found.")
    return ok(
        {
            "id": str(user.id),
            "email": user.email,
            "is_active": user.is_active,
            "is_email_verified": user.is_email_verified,
            "status": user.status,
            "created_at": user.created_at.isoformat(),
        },
        request_id=get_request_id(request),
    )


@router.put("/users/{user_id}/status")
async def admin_update_user_status(
    user_id: uuid.UUID,
    payload: UserStatusUpdateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_USERS_WRITE)),
    db: AsyncSession = Depends(get_db),
):
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found.")
    user.status = payload.status
    user.is_active = payload.is_active
    await record_audit(
        db,
        action="admin.user.status_updated",
        resource_type="user",
        actor_user_id=auth.id,
        target_user_id=user.id,
        resource_id=str(user.id),
        details=payload.model_dump(),
        request_id=get_request_id(request),
    )
    await db.commit()
    return ok({"id": str(user.id), "status": user.status, "is_active": user.is_active}, request_id=get_request_id(request))


# ---------------- Foods & Recipes ----------------
@router.get("/foods")
async def admin_list_foods(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_FOODS_WRITE)),
    db: AsyncSession = Depends(get_db),
):
    total = (await db.execute(select(func.count(Food.id)))).scalar_one()
    result = await db.execute(
        select(Food).order_by(Food.name.asc()).offset((page - 1) * page_size).limit(page_size)
    )
    items = [
        {
            "id": str(food.id),
            "name": food.name,
            "category": food.category,
            "brand": food.brand,
            "is_verified": food.is_verified,
            "allergens": food.allergens or [],
            "dietary_tags": food.dietary_tags or [],
        }
        for food in result.scalars().all()
    ]
    return ok(items, request_id=get_request_id(request), meta_extra={"total": total})


@router.get("/recipes")
async def admin_list_recipes(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_FOODS_WRITE)),
    db: AsyncSession = Depends(get_db),
):
    total = (await db.execute(select(func.count(Recipe.id)))).scalar_one()
    result = await db.execute(
        select(Recipe).order_by(Recipe.name.asc()).offset((page - 1) * page_size).limit(page_size)
    )
    items = [
        {
            "id": str(recipe.id),
            "name": recipe.name,
            "category": recipe.category,
            "servings": recipe.servings,
            "is_verified": recipe.is_verified,
            "allergens": recipe.allergens or [],
            "dietary_tags": recipe.dietary_tags or [],
        }
        for recipe in result.scalars().all()
    ]
    return ok(items, request_id=get_request_id(request), meta_extra={"total": total})


@router.post("/foods", status_code=status.HTTP_201_CREATED)
async def admin_create_food(
    payload: FoodCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_FOODS_WRITE)),
    db: AsyncSession = Depends(get_db),
):
    food = Food(
        name=payload.name,
        category=payload.category,
        region_code=payload.region_code,
        brand=payload.brand,
        default_serving_name=payload.default_serving_name,
        default_serving_g=payload.default_serving_g,
        allergens=payload.allergens,
        dietary_tags=payload.dietary_tags,
        data_quality="curated",
    )
    db.add(food)
    await db.flush()

    for code, amount in payload.nutrients_per_100g.items():
        nd = (
            await db.execute(select(NutrientDefinition).where(NutrientDefinition.code == code))
        ).scalar_one_or_none()
        if nd is not None:
            db.add(
                FoodNutrient(
                    food_id=food.id,
                    nutrient_id=nd.id,
                    amount_per_100g=amount,
                    unit=nd.unit,
                    provenance="admin_curated",
                )
            )
    await db.commit()
    await db.refresh(food)
    return ok({"id": str(food.id), "name": food.name}, request_id=get_request_id(request), status_code=201)


@router.put("/foods/{food_id}")
async def admin_update_food(
    food_id: uuid.UUID,
    payload: FoodCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_FOODS_WRITE)),
    db: AsyncSession = Depends(get_db),
):
    food = (await db.execute(select(Food).where(Food.id == food_id))).scalar_one_or_none()
    if food is None:
        raise NotFoundError("Food not found.")
    food.name = payload.name
    food.category = payload.category
    food.region_code = payload.region_code
    food.brand = payload.brand
    food.allergens = payload.allergens
    food.dietary_tags = payload.dietary_tags
    await db.commit()
    return ok({"id": str(food.id), "name": food.name}, request_id=get_request_id(request))


@router.delete("/foods/{food_id}", status_code=status.HTTP_204_NO_CONTENT)
async def admin_delete_food(
    food_id: uuid.UUID,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_FOODS_WRITE)),
    db: AsyncSession = Depends(get_db),
):
    food = (await db.execute(select(Food).where(Food.id == food_id))).scalar_one_or_none()
    if food is None:
        raise NotFoundError("Food not found.")
    await db.delete(food)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/foods/{food_id}/verify")
async def admin_verify_food(
    food_id: uuid.UUID,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_FOODS_VERIFY)),
    db: AsyncSession = Depends(get_db),
):
    food = (await db.execute(select(Food).where(Food.id == food_id))).scalar_one_or_none()
    if food is None:
        raise NotFoundError("Food not found.")
    food.is_verified = True
    food.verified_at = datetime.now(UTC)
    food.verified_by_user_id = auth.id
    await db.commit()
    return ok({"id": str(food.id), "is_verified": True}, request_id=get_request_id(request))


@router.post("/foods/import")
async def admin_import_foods(
    payload: FoodImportRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_FOODS_WRITE)),
    db: AsyncSession = Depends(get_db),
):
    if payload.source == "usda_fdc":
        client = USDAFoodDataClient()
        if not client.is_configured:
            raise IntegrationNotConfiguredError(
                "USDA FoodData Central API",
                message="USDA_API_KEY is required to import foods from USDA FDC.",
            )
        imported = 0
        for fdc_id in payload.fdc_ids:
            data = await client.get_food(fdc_id)
            food = Food(
                external_id=str(fdc_id),
                name=data.get("description", f"USDA Food {fdc_id}"),
                category=data.get("dataType", "usda"),
                data_quality="usda_fdc",
            )
            db.add(food)
            imported += 1
        await db.commit()
        return ok({"imported": imported, "source": "usda_fdc"}, request_id=get_request_id(request))

    imported = 0
    for f in payload.foods:
        db.add(
            Food(
                name=f.name,
                category=f.category,
                region_code=f.region_code,
                brand=f.brand,
                allergens=f.allergens,
                dietary_tags=f.dietary_tags,
                data_quality="curated",
            )
        )
        imported += 1
    await db.commit()
    return ok({"imported": imported, "source": "manual_batch"}, request_id=get_request_id(request))


@router.post("/recipes", status_code=status.HTTP_201_CREATED)
async def admin_create_recipe(
    payload: RecipeCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_FOODS_WRITE)),
    db: AsyncSession = Depends(get_db),
):
    recipe = Recipe(
        name=payload.name,
        description=payload.description,
        category=payload.category,
        region_code=payload.region_code,
        servings=payload.servings,
        prep_time_minutes=payload.prep_time_minutes,
        cook_time_minutes=payload.cook_time_minutes,
        dietary_tags=payload.dietary_tags,
        allergens=payload.allergens,
    )
    db.add(recipe)
    await db.flush()
    for ing in payload.ingredients:
        db.add(RecipeIngredient(recipe_id=recipe.id, **ing.model_dump()))
    for idx, step_text in enumerate(payload.instructions, start=1):
        db.add(RecipeInstruction(recipe_id=recipe.id, step_number=idx, instruction_text=step_text))
    await db.commit()
    return ok({"id": str(recipe.id), "name": recipe.name}, request_id=get_request_id(request), status_code=201)


@router.put("/recipes/{recipe_id}")
async def admin_update_recipe(
    recipe_id: uuid.UUID,
    payload: RecipeCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_FOODS_WRITE)),
    db: AsyncSession = Depends(get_db),
):
    recipe = (await db.execute(select(Recipe).where(Recipe.id == recipe_id))).scalar_one_or_none()
    if recipe is None:
        raise NotFoundError("Recipe not found.")
    recipe.name = payload.name
    recipe.description = payload.description
    recipe.category = payload.category
    recipe.servings = payload.servings
    await db.commit()
    return ok({"id": str(recipe.id), "name": recipe.name}, request_id=get_request_id(request))


@router.delete("/recipes/{recipe_id}", status_code=status.HTTP_204_NO_CONTENT)
async def admin_delete_recipe(
    recipe_id: uuid.UUID,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_FOODS_WRITE)),
    db: AsyncSession = Depends(get_db),
):
    recipe = (await db.execute(select(Recipe).where(Recipe.id == recipe_id))).scalar_one_or_none()
    if recipe is None:
        raise NotFoundError("Recipe not found.")
    await db.delete(recipe)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------- Nutrition Rules ----------------
@router.get("/nutrition-rules")
async def list_rules(
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_RULES_READ)),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(NutritionRule).order_by(NutritionRule.rule_code.asc(), NutritionRule.version.desc()))
    return ok([_serialize_rule(r) for r in res.scalars().all()], request_id=get_request_id(request))


@router.post("/nutrition-rules", status_code=status.HTTP_201_CREATED)
async def create_rule(
    payload: NutritionRuleCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_RULES_WRITE)),
    db: AsyncSession = Depends(get_db),
):
    existing = (
        await db.execute(
            select(func.max(NutritionRule.version)).where(NutritionRule.rule_code == payload.rule_code)
        )
    ).scalar_one()
    next_ver = (existing or 0) + 1
    rule = NutritionRule(
        rule_code=payload.rule_code,
        version=next_ver,
        condition_scope=payload.condition_scope,
        title=payload.title,
        description=payload.description,
        rule_definition=payload.rule_definition,
        evidence_source=payload.evidence_source,
        evidence_version=payload.evidence_version,
        publication_date=payload.publication_date,
        status="draft",
        clinically_approved=False,
        is_active=False,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return ok(_serialize_rule(rule), request_id=get_request_id(request), status_code=201)


@router.get("/nutrition-rules/{rule_id}")
async def get_rule(
    rule_id: uuid.UUID,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_RULES_READ)),
    db: AsyncSession = Depends(get_db),
):
    rule = (await db.execute(select(NutritionRule).where(NutritionRule.id == rule_id))).scalar_one_or_none()
    if rule is None:
        raise NotFoundError("Nutrition rule not found.")
    return ok(_serialize_rule(rule), request_id=get_request_id(request))


@router.put("/nutrition-rules/{rule_id}")
async def update_rule(
    rule_id: uuid.UUID,
    payload: NutritionRuleCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_RULES_WRITE)),
    db: AsyncSession = Depends(get_db),
):
    rule = (await db.execute(select(NutritionRule).where(NutritionRule.id == rule_id))).scalar_one_or_none()
    if rule is None:
        raise NotFoundError("Nutrition rule not found.")
    rule.title = payload.title
    rule.description = payload.description
    rule.rule_definition = payload.rule_definition
    rule.evidence_source = payload.evidence_source
    rule.evidence_version = payload.evidence_version
    rule.status = "draft"
    rule.clinically_approved = False
    await db.commit()
    return ok(_serialize_rule(rule), request_id=get_request_id(request))


@router.post("/nutrition-rules/{rule_id}/submit-review")
async def submit_rule_review(
    rule_id: uuid.UUID,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_RULES_WRITE)),
    db: AsyncSession = Depends(get_db),
):
    rule = (await db.execute(select(NutritionRule).where(NutritionRule.id == rule_id))).scalar_one_or_none()
    if rule is None:
        raise NotFoundError("Nutrition rule not found.")
    rule.status = "pending_review"
    await db.commit()
    return ok(_serialize_rule(rule), request_id=get_request_id(request))


@router.post("/nutrition-rules/{rule_id}/approve")
async def approve_rule(
    rule_id: uuid.UUID,
    payload: RuleReviewNoteRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_RULES_REVIEW)),
    db: AsyncSession = Depends(get_db),
):
    rule = (await db.execute(select(NutritionRule).where(NutritionRule.id == rule_id))).scalar_one_or_none()
    if rule is None:
        raise NotFoundError("Nutrition rule not found.")
    rule.status = "approved"
    rule.clinically_approved = True
    rule.is_active = True
    rule.reviewer_id = auth.id
    rule.review_date = datetime.now(UTC).date()
    db.add(RuleReview(rule_id=rule.id, reviewer_id=auth.id, decision="approved", notes=payload.notes))
    await db.commit()
    return ok(_serialize_rule(rule), request_id=get_request_id(request))


@router.post("/nutrition-rules/{rule_id}/reject")
async def reject_rule(
    rule_id: uuid.UUID,
    payload: RuleReviewNoteRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_RULES_REVIEW)),
    db: AsyncSession = Depends(get_db),
):
    rule = (await db.execute(select(NutritionRule).where(NutritionRule.id == rule_id))).scalar_one_or_none()
    if rule is None:
        raise NotFoundError("Nutrition rule not found.")
    rule.status = "rejected"
    rule.clinically_approved = False
    rule.is_active = False
    rule.reviewer_id = auth.id
    rule.review_date = datetime.now(UTC).date()
    db.add(RuleReview(rule_id=rule.id, reviewer_id=auth.id, decision="rejected", notes=payload.notes))
    await db.commit()
    return ok(_serialize_rule(rule), request_id=get_request_id(request))


@router.post("/nutrition-rules/{rule_id}/rollback")
async def rollback_rule(
    rule_id: uuid.UUID,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_RULES_REVIEW)),
    db: AsyncSession = Depends(get_db),
):
    rule = (await db.execute(select(NutritionRule).where(NutritionRule.id == rule_id))).scalar_one_or_none()
    if rule is None:
        raise NotFoundError("Nutrition rule not found.")
    rule.status = "rolled_back"
    rule.is_active = False
    await db.commit()
    return ok(_serialize_rule(rule), request_id=get_request_id(request))


# ---------------- AI Management ----------------
@router.get("/ai-providers")
async def admin_ai_providers(
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_AI_READ)),
):
    settings = get_settings()
    return ok(
        {
            "primary_gateway": "openrouter",
            "base_url": settings.openrouter_base_url,
            "api_key_configured": settings.openrouter_configured,
            "text_model": settings.openrouter_text_model,
            "text_model_configured": settings.openrouter_text_configured,
            "vision_model": settings.openrouter_vision_model,
            "vision_model_configured": settings.openrouter_vision_configured,
        },
        request_id=get_request_id(request),
    )


@router.get("/ai-usage")
async def admin_ai_usage(
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_AI_READ)),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(AIUsageLog).order_by(AIUsageLog.created_at.desc()).limit(200))
    items = [
        {
            "id": str(u.id),
            "model": u.model,
            "feature": u.feature,
            "input_tokens": u.input_tokens,
            "output_tokens": u.output_tokens,
            "estimated_cost_usd": float(u.estimated_cost_usd),
            "cost_is_estimate": u.cost_is_estimate,
            "status": u.status,
            "created_at": u.created_at.isoformat(),
        }
        for u in res.scalars().all()
    ]
    return ok(items, request_id=get_request_id(request))


@router.get("/ai-costs")
async def admin_ai_costs(
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_AI_READ)),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(
            AIUsageLog.model,
            func.count(AIUsageLog.id),
            func.coalesce(func.sum(AIUsageLog.input_tokens), 0),
            func.coalesce(func.sum(AIUsageLog.output_tokens), 0),
            func.coalesce(func.sum(AIUsageLog.estimated_cost_usd), 0),
        ).group_by(AIUsageLog.model)
    )
    breakdown = [
        {
            "model": row[0],
            "requests": int(row[1]),
            "input_tokens": int(row[2]),
            "output_tokens": int(row[3]),
            "estimated_cost_usd": float(row[4]),
            "cost_is_estimate": True,
        }
        for row in res.all()
    ]
    return ok(breakdown, request_id=get_request_id(request))


@router.get("/ai-errors")
async def admin_ai_errors(
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_AI_READ)),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(AIProviderLog).order_by(AIProviderLog.created_at.desc()).limit(200))
    items = [
        {
            "id": str(e.id),
            "request_id": e.request_id,
            "model": e.model,
            "error_type": e.error_type,
            "error_message": e.error_message,
            "http_status": e.http_status,
            "created_at": e.created_at.isoformat(),
        }
        for e in res.scalars().all()
    ]
    return ok(items, request_id=get_request_id(request))


@router.get("/prompts")
async def admin_list_prompts(
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_AI_READ)),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(AIPromptVersion).order_by(AIPromptVersion.prompt_key.asc()))
    return ok(
        [
            {
                "id": str(p.id),
                "prompt_key": p.prompt_key,
                "version": p.version,
                "is_active": p.is_active,
                "description": p.description,
            }
            for p in res.scalars().all()
        ],
        request_id=get_request_id(request),
    )


@router.post("/prompts", status_code=status.HTTP_201_CREATED)
async def admin_create_prompt(
    payload: PromptCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_AI_WRITE)),
    db: AsyncSession = Depends(get_db),
):
    p = AIPromptVersion(**payload.model_dump(), created_by_user_id=auth.id)
    db.add(p)
    await db.commit()
    await db.refresh(p)
    return ok({"id": str(p.id), "prompt_key": p.prompt_key, "version": p.version}, request_id=get_request_id(request), status_code=201)


@router.put("/prompts/{prompt_id}")
async def admin_update_prompt(
    prompt_id: uuid.UUID,
    payload: PromptCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_AI_WRITE)),
    db: AsyncSession = Depends(get_db),
):
    p = (await db.execute(select(AIPromptVersion).where(AIPromptVersion.id == prompt_id))).scalar_one_or_none()
    if p is None:
        raise NotFoundError("Prompt version not found.")
    p.system_prompt = payload.system_prompt
    p.description = payload.description
    p.is_active = payload.is_active
    await db.commit()
    return ok({"id": str(p.id), "is_active": p.is_active}, request_id=get_request_id(request))


# ---------------- Subscriptions & Analytics ----------------
@router.get("/subscriptions")
async def admin_list_subscriptions(
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_SUBSCRIPTIONS_READ)),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Subscription).order_by(Subscription.updated_at.desc()).limit(200))
    return ok(
        [
            {
                "id": str(s.id),
                "product_id": s.product_id,
                "status": s.status,
                "tier": s.tier,
                "expires_at": s.expires_at.isoformat() if s.expires_at else None,
            }
            for s in res.scalars().all()
        ],
        request_id=get_request_id(request),
    )


@router.get("/revenue")
async def admin_revenue(
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_SUBSCRIPTIONS_READ)),
    db: AsyncSession = Depends(get_db),
):
    total = (
        await db.execute(
            select(func.coalesce(func.sum(PurchaseEvent.amount_usd), 0)).where(
                PurchaseEvent.verification_status == "verified"
            )
        )
    ).scalar_one()
    return ok(
        {"verified_revenue_usd": float(total), "currency": "USD"},
        request_id=get_request_id(request),
    )


@router.get("/analytics/overview")
async def admin_analytics_overview(
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_ANALYTICS_READ)),
    db: AsyncSession = Depends(get_db),
):
    users_count = (await db.execute(select(func.count(User.id)))).scalar_one()
    foods_count = (await db.execute(select(func.count(Food.id)))).scalar_one()
    subs_count = (
        await db.execute(select(func.count(Subscription.id)).where(Subscription.status == "active"))
    ).scalar_one()
    return ok(
        {
            "total_users": int(users_count),
            "total_foods": int(foods_count),
            "active_subscriptions": int(subs_count),
        },
        request_id=get_request_id(request),
    )


@router.get("/analytics/users")
async def admin_analytics_users(
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_ANALYTICS_READ)),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(User.status, func.count(User.id)).group_by(User.status))
    return ok({row[0]: int(row[1]) for row in res.all()}, request_id=get_request_id(request))


@router.get("/analytics/retention")
async def admin_analytics_retention(
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_ANALYTICS_READ)),
    db: AsyncSession = Depends(get_db),
):
    total = (await db.execute(select(func.count(User.id)))).scalar_one()
    verified = (
        await db.execute(select(func.count(User.id)).where(User.is_email_verified.is_(True)))
    ).scalar_one()
    return ok(
        {
            "total_users": int(total),
            "verified_users": int(verified),
            "note": "Cohort retention requires longitudinal production usage data.",
        },
        request_id=get_request_id(request),
    )


@router.get("/audit-logs")
async def admin_audit_logs(
    request: Request,
    auth: AuthenticatedUser = Depends(require_permission(Permission.ADMIN_AUDIT_READ)),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(200))
    return ok(
        [
            {
                "id": str(a.id),
                "action": a.action,
                "resource_type": a.resource_type,
                "resource_id": a.resource_id,
                "actor_user_id": str(a.actor_user_id) if a.actor_user_id else None,
                "request_id": a.request_id,
                "created_at": a.created_at.isoformat(),
            }
            for a in res.scalars().all()
        ],
        request_id=get_request_id(request),
    )
