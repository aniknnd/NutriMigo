from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.exceptions import NotFoundError
from app.core.responses import ok
from app.database.session import get_db
from app.models.health import Medication
from app.schemas.health import MedicationCreateRequest

router = APIRouter(prefix="/medications", tags=["Medications"])


def _serialize(m: Medication) -> dict:
    return {
        "id": str(m.id),
        "name": m.name,
        "dosage": m.dosage,
        "frequency": m.frequency,
        "purpose": m.purpose,
        "started_date": m.started_date.isoformat() if m.started_date else None,
        "is_active": m.is_active,
        "notes": m.notes,
        "created_at": m.created_at.isoformat(),
    }


@router.get("")
async def list_medications(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Medication).where(Medication.user_id == auth.id).order_by(Medication.created_at.desc())
    )
    return ok([_serialize(m) for m in res.scalars().all()], request_id=get_request_id(request))


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_medication(
    payload: MedicationCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    item = Medication(user_id=auth.id, **payload.model_dump())
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return ok(_serialize(item), request_id=get_request_id(request), status_code=201)


@router.put("/{medication_id}")
async def update_medication(
    medication_id: uuid.UUID,
    payload: MedicationCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Medication).where(Medication.id == medication_id, Medication.user_id == auth.id)
    )
    item = res.scalar_one_or_none()
    if item is None:
        raise NotFoundError("Medication not found.")
    for k, v in payload.model_dump().items():
        setattr(item, k, v)
    await db.commit()
    await db.refresh(item)
    return ok(_serialize(item), request_id=get_request_id(request))


@router.delete("/{medication_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_medication(
    medication_id: uuid.UUID,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Medication).where(Medication.id == medication_id, Medication.user_id == auth.id)
    )
    item = res.scalar_one_or_none()
    if item is None:
        raise NotFoundError("Medication not found.")
    await db.delete(item)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
