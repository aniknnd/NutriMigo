from __future__ import annotations

import base64
import hashlib
import io
import uuid
from pathlib import Path

from PIL import Image, ImageOps

from app.core.config import get_settings
from app.core.exceptions import BadRequestError

ALLOWED_MIME_TYPES = {
    "image/jpeg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
}


def validate_and_sanitize_image(raw_bytes: bytes, declared_mime: str | None = None) -> tuple[bytes, str, int, int, str]:
    """Validate image bytes, verify MIME via Pillow, strip EXIF metadata, return clean bytes."""
    settings = get_settings()
    if not raw_bytes:
        raise BadRequestError("Uploaded image file is empty.", code="EMPTY_FILE")
    if len(raw_bytes) > settings.max_upload_size_bytes:
        raise BadRequestError(
            f"Image exceeds maximum allowed size of {settings.max_upload_size_bytes} bytes.",
            code="FILE_TOO_LARGE",
        )

    if declared_mime and declared_mime.lower() not in ALLOWED_MIME_TYPES:
        raise BadRequestError(
            f"Unsupported image MIME type: {declared_mime}. Allowed: JPEG, PNG, WEBP.",
            code="UNSUPPORTED_MEDIA_TYPE",
        )

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            fmt = (img.format or "").upper()
            if fmt not in ("JPEG", "PNG", "WEBP"):
                raise BadRequestError(
                    "Invalid or unsupported image content.", code="INVALID_IMAGE"
                )
            # Transpose using EXIF orientation, then save cleanly without EXIF
            img = ImageOps.exif_transpose(img)
            if fmt == "JPEG" and img.mode in ("RGBA", "P"):
                img = img.convert("RGB")
            width, height = img.size
            out = io.BytesIO()
            img.save(out, format=fmt)
            clean_bytes = out.getvalue()
            mime_type = f"image/{fmt.lower()}"
    except BadRequestError:
        raise
    except Exception as exc:
        raise BadRequestError("Uploaded file is not a valid image.", code="INVALID_IMAGE") from exc

    sha256_hash = hashlib.sha256(clean_bytes).hexdigest()
    return clean_bytes, mime_type, width, height, sha256_hash


def save_private_image(clean_bytes: bytes, user_id: uuid.UUID, mime_type: str) -> str:
    settings = get_settings()
    ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}.get(mime_type, "jpg")
    user_dir = Path(settings.storage_path) / "meal_images" / str(user_id)
    user_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4()}.{ext}"
    full_path = user_dir / filename
    full_path.write_bytes(clean_bytes)
    return str(Path("meal_images") / str(user_id) / filename)


def load_private_image_as_data_url(storage_key: str, mime_type: str) -> str:
    settings = get_settings()
    base = Path(settings.storage_path).resolve()
    target = (base / storage_key).resolve()
    if not str(target).startswith(str(base)):
        raise BadRequestError("Invalid storage key.", code="INVALID_STORAGE_KEY")
    if not target.exists():
        raise BadRequestError("Image file not found in storage.", code="IMAGE_NOT_FOUND")
    b64 = base64.b64encode(target.read_bytes()).decode("ascii")
    return f"data:{mime_type};base64,{b64}"


def delete_private_image(storage_key: str) -> None:
    settings = get_settings()
    base = Path(settings.storage_path).resolve()
    target = (base / storage_key).resolve()
    if str(target).startswith(str(base)) and target.exists():
        target.unlink()
