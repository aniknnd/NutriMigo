from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import configure_logging, get_logger
from app.core.responses import error_response, ok
from app.database.session import dispose_engine, get_engine

logger = get_logger("main")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info(
        "app_startup",
        env=settings.app_env,
        openrouter_configured=settings.openrouter_configured,
        google_play_configured=settings.google_play_configured,
        usda_configured=settings.usda_configured,
    )
    yield
    await dispose_engine()
    logger.info("app_shutdown")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=(
            "Production-oriented backend API for AI Health Companion (NutriMigo). "
            "This API provides endpoints for user management, nutrition tracking, "
            "AI-powered health insights, and integration with external services like "
            "OpenRouter, USDA FoodData Central, and Google Play. "
        ),
        openapi_url="/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_id_and_security_headers(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        return error_response(
            code=exc.code,
            message=exc.message,
            request_id=getattr(request.state, "request_id", str(uuid.uuid4())),
            status_code=exc.status_code,
            details=exc.details,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        details = [
            {
                "loc": [str(x) for x in err.get("loc", [])],
                "msg": err.get("msg", ""),
                "type": err.get("type", ""),
            }
            for err in exc.errors()
        ]
        return error_response(
            code="VALIDATION_ERROR",
            message="Request validation failed",
            request_id=getattr(request.state, "request_id", str(uuid.uuid4())),
            status_code=422,
            details=details,
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        return error_response(
            code="HTTP_ERROR",
            message=str(exc.detail),
            request_id=getattr(request.state, "request_id", str(uuid.uuid4())),
            status_code=exc.status_code,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        req_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        logger.error("unhandled_exception", request_id=req_id, error=type(exc).__name__)
        return error_response(
            code="INTERNAL_SERVER_ERROR",
            message="An internal error occurred.",
            request_id=req_id,
            status_code=500,
        )

    @app.get("/health/live", tags=["Health"])
    async def health_live(request: Request):
        return ok({"status": "alive"}, request_id=getattr(request.state, "request_id", str(uuid.uuid4())))

    @app.get("/admin", include_in_schema=False)
    async def admin_dashboard():
        dashboard_path = Path(__file__).resolve().parent / "static" / "admin.html"
        return FileResponse(dashboard_path, media_type="text/html")

    @app.get("/health/ready", tags=["Health"])
    async def health_ready(request: Request):
        db_ok = False
        journal_mode = "unknown"
        foreign_keys = False
        busy_timeout = 0
        try:
            engine = get_engine()
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
                jm_row = (await conn.execute(text("PRAGMA journal_mode;"))).first()
                fk_row = (await conn.execute(text("PRAGMA foreign_keys;"))).first()
                bt_row = (await conn.execute(text("PRAGMA busy_timeout;"))).first()
                journal_mode = str(jm_row[0]).lower() if jm_row else "unknown"
                foreign_keys = bool(fk_row and int(fk_row[0]) == 1)
                busy_timeout = int(bt_row[0]) if bt_row else 0
            db_ok = True
        except Exception:
            db_ok = False

        status_str = "ready" if db_ok else "degraded"
        code = 200 if db_ok else 503
        return ok(
            {
                "status": status_str,
                "security_enabled": settings.security,
                "database": {
                    "engine": "sqlite3",
                    "connected": db_ok,
                    "journal_mode": journal_mode,
                    "foreign_keys": foreign_keys,
                    "busy_timeout_ms": busy_timeout,
                },
                "integrations": {
                    "openrouter_api_key": settings.openrouter_configured,
                    "openrouter_text_model": settings.openrouter_text_configured,
                    "openrouter_vision_model": settings.openrouter_vision_configured,
                    "usda_fdc": settings.usda_configured,
                    "google_play": settings.google_play_configured,
                },
            },
            request_id=getattr(request.state, "request_id", str(uuid.uuid4())),
            status_code=code,
        )

    app.include_router(api_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
