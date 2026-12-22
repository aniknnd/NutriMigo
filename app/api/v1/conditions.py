from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.exceptions import NotFoundError
from app.core.responses import ok
from app.database.session import get_db
from app.models.health import HealthCondition
from app.schemas.health import ConditionCreateRequest

router = APIRouter(prefix="/conditions", tags=["Health Conditions"])


def _serialize(c: HealthCondition) -> dict:
    return {
        "id": str(c.id),
        "condition_code": c.condition_code,
        "display_name": c.display_name,
        "severity": c.severity,
        "diagnosed_date": c.diagnosed_date.isoformat() if c.diagnosed_date else None,
        "is_active": c.is_active,
        "notes": c.notes,
        "created_at": c.created_at.isoformat(),
    }


@router.get("")
async def list_conditions(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(HealthCondition)
        .where(HealthCondition.user_id == auth.id)
        .order_by(HealthCondition.created_at.desc())
    )
    items = [_serialize(c) for c in res.scalars().all()]
    return ok(items, request_id=get_request_id(request))


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_condition(
    payload: ConditionCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    item = HealthCondition(user_id=auth.id, **payload.model_dump())
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return ok(_serialize(item), request_id=get_request_id(request), status_code=201)


@router.put("/{condition_id}")
async def update_condition(
    condition_id: uuid.UUID,
    payload: ConditionCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(HealthCondition).where(
            HealthCondition.id == condition_id, HealthCondition.user_id == auth.id
        )
    )
    item = res.scalar_one_or_none()
    if item is None:
        raise NotFoundError("Condition not found.")
    for k, v in payload.model_dump().items():
        setattr(item, k, v)
    await db.commit()
    await db.refresh(item)
    return ok(_serialize(item), request_id=get_request_id(request))


@router.delete("/{condition_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_condition(
    condition_id: uuid.UUID,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(HealthCondition).where(
            HealthCondition.id == condition_id, HealthCondition.user_id == auth.id
        )
    )
    item = res.scalar_one_or_none()
    if item is None:
        raise NotFoundError("Condition not found.")
    await db.delete(item)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
