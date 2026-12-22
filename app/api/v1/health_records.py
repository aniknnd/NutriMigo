from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.exceptions import NotFoundError
from app.core.responses import ok
from app.database.session import get_db
from app.models.health import HealthRecord, WeightLog
from app.schemas.health import (
    GlucoseCreateRequest,
    HealthRecordCreateRequest,
    LabCreateRequest,
    WeightLogCreateRequest,
)

router = APIRouter(prefix="/health", tags=["Health Tracking"])


def _serialize_record(r: HealthRecord) -> dict:
    return {
        "id": str(r.id),
        "record_type": r.record_type,
        "value_numeric": float(r.value_numeric),
        "secondary_value_numeric": float(r.secondary_value_numeric)
        if r.secondary_value_numeric is not None
        else None,
        "unit": r.unit,
        "context": r.context,
        "measured_at": r.measured_at.isoformat(),
        "source": r.source,
        "notes": r.notes,
    }


def _serialize_weight(w: WeightLog) -> dict:
    return {
        "id": str(w.id),
        "weight_kg": float(w.weight_kg),
        "waist_cm": float(w.waist_cm) if w.waist_cm is not None else None,
        "body_fat_pct": float(w.body_fat_pct) if w.body_fat_pct is not None else None,
        "measured_at": w.measured_at.isoformat(),
        "notes": w.notes,
    }


@router.post("/records", status_code=status.HTTP_201_CREATED)
async def create_record(
    payload: HealthRecordCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rec = HealthRecord(
        user_id=auth.id,
        record_type=payload.record_type,
        value_numeric=payload.value_numeric,
        secondary_value_numeric=payload.secondary_value_numeric,
        unit=payload.unit,
        context=payload.context,
        measured_at=payload.measured_at or datetime.now(UTC),
        source=payload.source,
        notes=payload.notes,
    )
    db.add(rec)
    await db.commit()
    await db.refresh(rec)
    return ok(_serialize_record(rec), request_id=get_request_id(request), status_code=201)


@router.get("/records")
async def list_records(
    request: Request,
    record_type: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(HealthRecord).where(HealthRecord.user_id == auth.id)
    if record_type:
        stmt = stmt.where(HealthRecord.record_type == record_type)
    res = await db.execute(
        stmt.order_by(HealthRecord.measured_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return ok([_serialize_record(r) for r in res.scalars().all()], request_id=get_request_id(request))


@router.get("/records/{record_id}")
async def get_record(
    record_id: uuid.UUID,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(HealthRecord).where(HealthRecord.id == record_id, HealthRecord.user_id == auth.id)
    )
    rec = res.scalar_one_or_none()
    if rec is None:
        raise NotFoundError("Health record not found.")
    return ok(_serialize_record(rec), request_id=get_request_id(request))


@router.put("/records/{record_id}")
async def update_record(
    record_id: uuid.UUID,
    payload: HealthRecordCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(HealthRecord).where(HealthRecord.id == record_id, HealthRecord.user_id == auth.id)
    )
    rec = res.scalar_one_or_none()
    if rec is None:
        raise NotFoundError("Health record not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        if k == "measured_at" and v is None:
            continue
        setattr(rec, k, v)
    await db.commit()
    await db.refresh(rec)
    return ok(_serialize_record(rec), request_id=get_request_id(request))


@router.delete("/records/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_record(
    record_id: uuid.UUID,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(HealthRecord).where(HealthRecord.id == record_id, HealthRecord.user_id == auth.id)
    )
    rec = res.scalar_one_or_none()
    if rec is None:
        raise NotFoundError("Health record not found.")
    await db.delete(rec)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/weight", status_code=status.HTTP_201_CREATED)
async def create_weight(
    payload: WeightLogCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    w = WeightLog(
        user_id=auth.id,
        weight_kg=payload.weight_kg,
        waist_cm=payload.waist_cm,
        body_fat_pct=payload.body_fat_pct,
        measured_at=payload.measured_at or datetime.now(UTC),
        notes=payload.notes,
    )
    db.add(w)
    await db.commit()
    await db.refresh(w)
    return ok(_serialize_weight(w), request_id=get_request_id(request), status_code=201)


@router.get("/weight")
async def list_weight(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(WeightLog).where(WeightLog.user_id == auth.id).order_by(WeightLog.measured_at.desc())
    )
    return ok([_serialize_weight(w) for w in res.scalars().all()], request_id=get_request_id(request))


@router.put("/weight/{record_id}")
async def update_weight(
    record_id: uuid.UUID,
    payload: WeightLogCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(WeightLog).where(WeightLog.id == record_id, WeightLog.user_id == auth.id)
    )
    w = res.scalar_one_or_none()
    if w is None:
        raise NotFoundError("Weight log not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        if k == "measured_at" and v is None:
            continue
        setattr(w, k, v)
    await db.commit()
    await db.refresh(w)
    return ok(_serialize_weight(w), request_id=get_request_id(request))


@router.delete("/weight/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_weight(
    record_id: uuid.UUID,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(WeightLog).where(WeightLog.id == record_id, WeightLog.user_id == auth.id)
    )
    w = res.scalar_one_or_none()
    if w is None:
        raise NotFoundError("Weight log not found.")
    await db.delete(w)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/glucose", status_code=status.HTTP_201_CREATED)
async def create_glucose(
    payload: GlucoseCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rec = HealthRecord(
        user_id=auth.id,
        record_type="blood_glucose",
        value_numeric=payload.value,
        unit=payload.unit,
        context=payload.context,
        measured_at=payload.measured_at or datetime.now(UTC),
        source="manual",
        notes=payload.notes,
    )
    db.add(rec)
    await db.commit()
    await db.refresh(rec)
    return ok(_serialize_record(rec), request_id=get_request_id(request), status_code=201)


@router.post("/labs", status_code=status.HTTP_201_CREATED)
async def create_lab(
    payload: LabCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rec = HealthRecord(
        user_id=auth.id,
        record_type=payload.lab_type,
        value_numeric=payload.value,
        unit=payload.unit,
        context="lab_result",
        measured_at=payload.measured_at or datetime.now(UTC),
        source="manual",
        notes=payload.notes,
    )
    db.add(rec)
    await db.commit()
    await db.refresh(rec)
    return ok(_serialize_record(rec), request_id=get_request_id(request), status_code=201)


@router.get("/progress")
async def get_progress(
    request: Request,
    days: int = Query(default=30, ge=7, le=365),
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    since = datetime.now(UTC) - timedelta(days=days)
    w_res = await db.execute(
        select(WeightLog)
        .where(WeightLog.user_id == auth.id, WeightLog.measured_at >= since)
        .order_by(WeightLog.measured_at.asc())
    )
    r_res = await db.execute(
        select(HealthRecord)
        .where(HealthRecord.user_id == auth.id, HealthRecord.measured_at >= since)
        .order_by(HealthRecord.measured_at.asc())
    )
    weights = w_res.scalars().all()
    records = r_res.scalars().all()

    weight_change = None
    if len(weights) >= 2:
        weight_change = round(float(weights[-1].weight_kg - weights[0].weight_kg), 2)

    return ok(
        {
            "period_days": days,
            "weight_entries": [_serialize_weight(w) for w in weights],
            "weight_change_kg": weight_change,
            "glucose_entries": [
                _serialize_record(r) for r in records if r.record_type == "blood_glucose"
            ],
            "lab_entries": [
                _serialize_record(r) for r in records if r.record_type != "blood_glucose"
            ],
            "disclaimer": "Trends are informational summaries only and do not represent a medical diagnosis.",
        },
        request_id=get_request_id(request),
    )
