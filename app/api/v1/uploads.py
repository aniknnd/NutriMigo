from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.dependencies import AuthenticatedUser, get_current_user, get_request_id
from app.core.exceptions import NotFoundError
from app.core.rate_limiter import check_rate_limit
from app.core.responses import ok
from app.database.session import get_db
from app.models.meal import MealImage
from app.services.storage import save_private_image, validate_and_sanitize_image

router = APIRouter(prefix="/uploads", tags=["Uploads"])


class UploadCompleteRequest(BaseModel):
    image_id: uuid.UUID


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload_image(
    request: Request,
    file: UploadFile = File(...),
    purpose: str = Form(default="meal_scan"),
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    check_rate_limit(f"upload:{auth.id}", get_settings().upload_rate_limit_per_minute)
    raw = await file.read()
    clean_bytes, mime_type, width, height, sha256_hash = validate_and_sanitize_image(
        raw, declared_mime=file.content_type
    )
    storage_key = save_private_image(clean_bytes, auth.id, mime_type)

    img = MealImage(
        user_id=auth.id,
        storage_key=storage_key,
        original_filename=(file.filename or "upload")[:255],
        mime_type=mime_type,
        file_size_bytes=len(clean_bytes),
        width_px=width,
        height_px=height,
        sha256_hash=sha256_hash,
        upload_status="uploaded",
        exif_stripped=True,
    )
    db.add(img)
    await db.commit()
    await db.refresh(img)

    return ok(
        {
            "image_id": str(img.id),
            "mime_type": img.mime_type,
            "file_size_bytes": img.file_size_bytes,
            "width_px": img.width_px,
            "height_px": img.height_px,
            "exif_stripped": img.exif_stripped,
            "upload_status": img.upload_status,
            "purpose": purpose,
        },
        request_id=get_request_id(request),
        status_code=201,
    )


@router.post("/complete")
async def complete_upload(
    payload: UploadCompleteRequest,
    request: Request,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(MealImage).where(MealImage.id == payload.image_id, MealImage.user_id == auth.id)
    )
    img = res.scalar_one_or_none()
    if img is None:
        raise NotFoundError("Uploaded image not found.")
    img.upload_status = "completed"
    await db.commit()
    return ok(
        {
            "image_id": str(img.id),
            "upload_status": img.upload_status,
        },
        request_id=get_request_id(request),
    )
