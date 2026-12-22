from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.responses import ok
from app.database.session import get_db
from app.models.auth import UserProfile
from app.models.health import HealthGoal
from app.schemas.health import (
    GoalUpdateRequest,
    ProfilePreferencesRequest,
    ProfileUpdateRequest,
)

router = APIRouter(prefix="/profile", tags=["Profile"])


def _d(v: Decimal | None) -> float | None:
    return float(v) if v is not None else None


async def _get_or_create_profile(db: AsyncSession, user_id) -> UserProfile:
    res = await db.execute(select(UserProfile).where(UserProfile.user_id == user_id))
    profile = res.scalar_one_or_none()
    if profile is None:
        profile = UserProfile(user_id=user_id, timezone="UTC")
        db.add(profile)
        await db.commit()
        await db.refresh(profile)
    return profile


def _serialize_profile(p: UserProfile) -> dict:
    return {
        "user_id": str(p.user_id),
        "display_name": p.display_name,
        "birth_year": p.birth_year,
        "sex": p.sex,
        "height_cm": _d(p.height_cm),
        "weight_kg": _d(p.weight_kg),
        "waist_cm": _d(p.waist_cm),
        "country": p.country,
        "timezone": p.timezone,
        "activity_level": p.activity_level,
        "budget_tier": p.budget_tier,
        "dietary_preferences": p.dietary_preferences or {},
        "intolerances": p.intolerances or [],
        "meal_schedule": p.meal_schedule or {},
        "clinician_restrictions": p.clinician_restrictions or [],
    }


def _serialize_goal(g: HealthGoal) -> dict:
    return {
        "user_id": str(g.user_id),
        "goal_type": g.goal_type,
        "target_calories_kcal": _d(g.target_calories_kcal),
        "target_carbs_g": _d(g.target_carbs_g),
        "target_protein_g": _d(g.target_protein_g),
        "target_fat_g": _d(g.target_fat_g),
        "target_fiber_g": _d(g.target_fiber_g),
        "target_sugar_g": _d(g.target_sugar_g),
        "target_sodium_mg": _d(g.target_sodium_mg),
        "target_weight_kg": _d(g.target_weight_kg),
        "target_waist_cm": _d(g.target_waist_cm),
        "clinician_approved": g.clinician_approved,
    }


@router.get("")
async def get_profile(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    profile = await _get_or_create_profile(db, auth.id)
    return ok(_serialize_profile(profile), request_id=get_request_id(request))


@router.put("")
async def update_profile(
    payload: ProfileUpdateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    profile = await _get_or_create_profile(db, auth.id)
    data = payload.model_dump(exclude_unset=True)
    for key, val in data.items():
        if key == "country" and isinstance(val, str):
            val = val.upper()
        setattr(profile, key, val)
    await db.commit()
    await db.refresh(profile)
    return ok(_serialize_profile(profile), request_id=get_request_id(request))


@router.get("/preferences")
async def get_preferences(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    profile = await _get_or_create_profile(db, auth.id)
    return ok(
        {
            "dietary_preferences": profile.dietary_preferences or {},
            "intolerances": profile.intolerances or [],
            "meal_schedule": profile.meal_schedule or {},
            "clinician_restrictions": profile.clinician_restrictions or [],
        },
        request_id=get_request_id(request),
    )


@router.put("/preferences")
async def update_preferences(
    payload: ProfilePreferencesRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    profile = await _get_or_create_profile(db, auth.id)
    profile.dietary_preferences = payload.dietary_preferences
    profile.intolerances = payload.intolerances
    profile.meal_schedule = payload.meal_schedule
    profile.clinician_restrictions = payload.clinician_restrictions
    await db.commit()
    await db.refresh(profile)
    return ok(
        {
            "dietary_preferences": profile.dietary_preferences or {},
            "intolerances": profile.intolerances or [],
            "meal_schedule": profile.meal_schedule or {},
            "clinician_restrictions": profile.clinician_restrictions or [],
        },
        request_id=get_request_id(request),
    )


@router.get("/goals")
async def get_goals(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(HealthGoal).where(HealthGoal.user_id == auth.id))
    goal = res.scalar_one_or_none()
    if goal is None:
        goal = HealthGoal(user_id=auth.id, goal_type="maintenance")
        db.add(goal)
        await db.commit()
        await db.refresh(goal)
    return ok(_serialize_goal(goal), request_id=get_request_id(request))


@router.put("/goals")
async def update_goals(
    payload: GoalUpdateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(HealthGoal).where(HealthGoal.user_id == auth.id))
    goal = res.scalar_one_or_none()
    if goal is None:
        goal = HealthGoal(user_id=auth.id)
        db.add(goal)
    for key, val in payload.model_dump(exclude_unset=True).items():
        setattr(goal, key, val)
    await db.commit()
    await db.refresh(goal)
    return ok(_serialize_goal(goal), request_id=get_request_id(request))
