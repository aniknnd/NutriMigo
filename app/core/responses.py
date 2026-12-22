from __future__ import annotations

from typing import Any

from fastapi.responses import JSONResponse


def ok(
    data: Any,
    request_id: str,
    status_code: int = 200,
    meta_extra: dict[str, Any] | None = None,
) -> JSONResponse:
    meta: dict[str, Any] = {"request_id": request_id}
    if meta_extra:
        meta.update(meta_extra)
    return JSONResponse(
        status_code=status_code,
        content={
            "success": True,
            "data": data,
            "meta": meta,
        },
    )


def envelope(data: Any, request_id: str, meta_extra: dict[str, Any] | None = None) -> dict[str, Any]:
    meta: dict[str, Any] = {"request_id": request_id}
    if meta_extra:
        meta.update(meta_extra)
    return {
        "success": True,
        "data": data,
        "meta": meta,
    }


def error_response(
    code: str,
    message: str,
    request_id: str,
    status_code: int = 400,
    details: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "success": False,
            "error": {
                "code": code,
                "message": message,
                "details": details or [],
            },
            "meta": {"request_id": request_id},
        },
    )
