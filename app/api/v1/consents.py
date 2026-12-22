from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.exceptions import NotFoundError
from app.core.responses import ok
from app.database.session import get_db
from app.models.auth import UserConsent
from app.schemas.health import ConsentCreateRequest

router = APIRouter(prefix="/consents", tags=["Consents"])


def _serialize(c: UserConsent) -> dict:
    return {
        "id": str(c.id),
        "consent_type": c.consent_type,
        "version": c.version,
        "granted": c.granted,
        "granted_at": c.granted_at.isoformat(),
        "revoked_at": c.revoked_at.isoformat() if c.revoked_at else None,
        "metadata_json": c.metadata_json or {},
    }


@router.get("")
async def list_consents(
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(UserConsent)
        .where(UserConsent.user_id == auth.id)
        .order_by(UserConsent.granted_at.desc())
    )
    return ok([_serialize(c) for c in res.scalars().all()], request_id=get_request_id(request))


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_consent(
    payload: ConsentCreateRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ip = request.client.host if request.client else None
    item = UserConsent(
        user_id=auth.id,
        consent_type=payload.consent_type,
        version=payload.version,
        granted=payload.granted,
        granted_at=datetime.now(UTC),
        ip_address=ip,
        metadata_json=payload.metadata_json,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return ok(_serialize(item), request_id=get_request_id(request), status_code=201)


@router.delete("/{consent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_consent(
    consent_id: uuid.UUID,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(UserConsent).where(UserConsent.id == consent_id, UserConsent.user_id == auth.id)
    )
    item = res.scalar_one_or_none()
    if item is None:
        raise NotFoundError("Consent record not found.")
    item.granted = False
    item.revoked_at = datetime.now(UTC)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
