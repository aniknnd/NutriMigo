from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.exceptions import NotFoundError
from app.core.responses import ok
from app.database.session import get_db
from app.models.health import Allergy
from app.schemas.health import AllergyCreateRequest

router = APIRouter(prefix="/allergies", tags=["Allergies"])


def _serialize(a: Allergy) -> dict:
    return {
        "id": str(a.id),
        "allergen": a.allergen,
        "category": a.category,
        "severity": a.severity,
        "reaction": a.reaction,
        "is_active": a.is_active,
        "created_at": a.created_at.isoformat(),
    }


@router.get("")
async def list_allergies(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Allergy).where(Allergy.user_id == auth.id).order_by(Allergy.created_at.desc())
    )
    return ok([_serialize(a) for a in res.scalars().all()], request_id=get_request_id(request))


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_allergy(
    payload: AllergyCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    item = Allergy(user_id=auth.id, **payload.model_dump())
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return ok(_serialize(item), request_id=get_request_id(request), status_code=201)


@router.put("/{allergy_id}")
async def update_allergy(
    allergy_id: uuid.UUID,
    payload: AllergyCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Allergy).where(Allergy.id == allergy_id, Allergy.user_id == auth.id)
    )
    item = res.scalar_one_or_none()
    if item is None:
        raise NotFoundError("Allergy not found.")
    for k, v in payload.model_dump().items():
        setattr(item, k, v)
    await db.commit()
    await db.refresh(item)
    return ok(_serialize(item), request_id=get_request_id(request))


@router.delete("/{allergy_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_allergy(
    allergy_id: uuid.UUID,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Allergy).where(Allergy.id == allergy_id, Allergy.user_id == auth.id)
    )
    item = res.scalar_one_or_none()
    if item is None:
        raise NotFoundError("Allergy not found.")
    await db.delete(item)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
