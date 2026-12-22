from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.responses import ok
from app.database.session import get_db
from app.models.health import HealthRecord, WeightLog
from app.models.meal import Meal, NutritionSnapshot
from app.nutrition.calculator import aggregate_nutrients, serialize_nutrient_dict

router = APIRouter(prefix="/reports", tags=["Reports"])


async def _build_period_report(
    db: AsyncSession, user_id, start_date: date, end_date: date
) -> dict:
    start_dt = datetime.combine(start_date, time.min, tzinfo=UTC)
    end_dt = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=UTC)

    meals_res = await db.execute(
        select(Meal).where(Meal.user_id == user_id, Meal.eaten_at >= start_dt, Meal.eaten_at < end_dt)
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

    totals, missing = aggregate_nutrients(snap_dicts) if snap_dicts else ({}, [])
    w_res = await db.execute(
        select(WeightLog)
        .where(
            WeightLog.user_id == user_id,
            WeightLog.measured_at >= start_dt,
            WeightLog.measured_at < end_dt,
        )
        .order_by(WeightLog.measured_at.asc())
    )
    g_res = await db.execute(
        select(HealthRecord)
        .where(
            HealthRecord.user_id == user_id,
            HealthRecord.record_type == "blood_glucose",
            HealthRecord.measured_at >= start_dt,
            HealthRecord.measured_at < end_dt,
        )
        .order_by(HealthRecord.measured_at.asc())
    )

    total_days = max(1, (end_date - start_date).days + 1)
    days_with_meals = len({m.eaten_at.date() for m in meals})
    completeness_note = (
        "complete_logging_window"
        if days_with_meals >= total_days and len(meals) >= total_days * 2
        else "incomplete_logging_do_not_treat_as_full_assessment"
    )

    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "period_days": total_days,
        "recorded_meals": len(meals),
        "days_with_meals": days_with_meals,
        "data_completeness": completeness_note,
        "nutrient_totals": serialize_nutrient_dict(totals),
        "missing_or_partial_nutrients": missing,
        "weight_history": [
            {"measured_at": w.measured_at.isoformat(), "weight_kg": float(w.weight_kg)}
            for w in w_res.scalars().all()
        ],
        "glucose_history": [
            {
                "measured_at": g.measured_at.isoformat(),
                "value": float(g.value_numeric),
                "unit": g.unit,
                "context": g.context,
            }
            for g in g_res.scalars().all()
        ],
    }


@router.get("/daily")
async def daily_report(
    request: Request,
    target_date: date | None = Query(default=None, alias="date"),
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    day = target_date or datetime.now(UTC).date()
    report = await _build_period_report(db, auth.id, day, day)
    return ok(report, request_id=get_request_id(request))


@router.get("/weekly")
async def weekly_report(
    request: Request,
    end_date: date | None = Query(default=None),
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    end = end_date or datetime.now(UTC).date()
    start = end - timedelta(days=6)
    report = await _build_period_report(db, auth.id, start, end)
    return ok(report, request_id=get_request_id(request))


@router.get("/monthly")
async def monthly_report(
    request: Request,
    end_date: date | None = Query(default=None),
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    end = end_date or datetime.now(UTC).date()
    start = end - timedelta(days=29)
    report = await _build_period_report(db, auth.id, start, end)
    return ok(report, request_id=get_request_id(request))
