from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.responses import ok
from app.database.session import get_db
from app.models.ai import AIConversation
from app.models.auth import UserConsent, UserProfile
from app.models.diet import DietPlan
from app.models.health import (
    Allergy,
    HealthCondition,
    HealthGoal,
    HealthRecord,
    Medication,
    WeightLog,
)
from app.models.meal import Meal
from app.models.system import AccountDeletionRequest
from app.services.audit import record_audit

router = APIRouter(prefix="/account", tags=["Privacy & Data Management"])


class DeletionRequestPayload(BaseModel):
    reason: str | None = Field(default=None, max_length=255)


@router.get("/export")
async def export_user_data(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    profile = (
        await db.execute(select(UserProfile).where(UserProfile.user_id == auth.id))
    ).scalar_one_or_none()
    conditions = (
        await db.execute(select(HealthCondition).where(HealthCondition.user_id == auth.id))
    ).scalars().all()
    meds = (
        await db.execute(select(Medication).where(Medication.user_id == auth.id))
    ).scalars().all()
    allergies = (
        await db.execute(select(Allergy).where(Allergy.user_id == auth.id))
    ).scalars().all()
    goals = (
        await db.execute(select(HealthGoal).where(HealthGoal.user_id == auth.id))
    ).scalar_one_or_none()
    records = (
        await db.execute(select(HealthRecord).where(HealthRecord.user_id == auth.id))
    ).scalars().all()
    weights = (
        await db.execute(select(WeightLog).where(WeightLog.user_id == auth.id))
    ).scalars().all()
    meals = (
        await db.execute(select(Meal).where(Meal.user_id == auth.id))
    ).scalars().all()
    plans = (
        await db.execute(select(DietPlan).where(DietPlan.user_id == auth.id))
    ).scalars().all()
    convs = (
        await db.execute(select(AIConversation).where(AIConversation.user_id == auth.id))
    ).scalars().all()
    consents = (
        await db.execute(select(UserConsent).where(UserConsent.user_id == auth.id))
    ).scalars().all()

    export = {
        "exported_at": datetime.now(UTC).isoformat(),
        "user": {"id": str(auth.id), "email": auth.user.email},
        "profile": {
            "display_name": profile.display_name if profile else None,
            "birth_year": profile.birth_year if profile else None,
            "sex": profile.sex if profile else None,
            "country": profile.country if profile else None,
            "timezone": profile.timezone if profile else "UTC",
        },
        "conditions": [
            {"id": str(c.id), "condition_code": c.condition_code, "display_name": c.display_name}
            for c in conditions
        ],
        "medications": [{"id": str(m.id), "name": m.name, "dosage": m.dosage} for m in meds],
        "allergies": [{"id": str(a.id), "allergen": a.allergen, "severity": a.severity} for a in allergies],
        "goal_type": goals.goal_type if goals else None,
        "health_records": [
            {
                "id": str(r.id),
                "record_type": r.record_type,
                "value": float(r.value_numeric),
                "unit": r.unit,
                "measured_at": r.measured_at.isoformat(),
            }
            for r in records
        ],
        "weight_logs": [
            {"id": str(w.id), "weight_kg": float(w.weight_kg), "measured_at": w.measured_at.isoformat()}
            for w in weights
        ],
        "meals": [
            {"id": str(m.id), "meal_type": m.meal_type, "title": m.title, "eaten_at": m.eaten_at.isoformat()}
            for m in meals
        ],
        "diet_plans": [{"id": str(p.id), "title": p.title, "status": p.status} for p in plans],
        "conversations": [{"id": str(c.id), "title": c.title} for c in convs],
        "consents": [
            {"consent_type": c.consent_type, "version": c.version, "granted": c.granted}
            for c in consents
        ],
    }
    return ok(export, request_id=get_request_id(request))


@router.post("/deletion-request", status_code=status.HTTP_202_ACCEPTED)
async def request_account_deletion(
    payload: DeletionRequestPayload,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    req = AccountDeletionRequest(
        user_id=auth.id,
        status="pending",
        reason=payload.reason,
        requested_at=datetime.now(UTC),
    )
    db.add(req)
    await record_audit(
        db,
        action="account.deletion_requested",
        resource_type="user",
        actor_user_id=auth.id,
        target_user_id=auth.id,
        resource_id=str(auth.id),
        request_id=get_request_id(request),
    )
    await db.commit()
    await db.refresh(req)
    return ok(
        {
            "request_id": str(req.id),
            "status": req.status,
            "requested_at": req.requested_at.isoformat(),
        },
        request_id=get_request_id(request),
        status_code=202,
    )


@router.get("/deletion-status")
async def get_deletion_status(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(AccountDeletionRequest)
        .where(AccountDeletionRequest.user_id == auth.id)
        .order_by(AccountDeletionRequest.requested_at.desc())
        .limit(1)
    )
    req = res.scalar_one_or_none()
    if req is None:
        return ok({"has_request": False, "status": "none"}, request_id=get_request_id(request))
    return ok(
        {
            "has_request": True,
            "request_id": str(req.id),
            "status": req.status,
            "requested_at": req.requested_at.isoformat(),
            "completed_at": req.completed_at.isoformat() if req.completed_at else None,
        },
        request_id=get_request_id(request),
    )
