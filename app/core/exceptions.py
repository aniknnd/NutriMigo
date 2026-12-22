from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Base structured application error."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or []


class BadRequestError(AppError):
    def __init__(self, message: str = "Invalid request", code: str = "BAD_REQUEST", details=None):
        super().__init__(code=code, message=message, status_code=400, details=details)


class UnauthorizedError(AppError):
    def __init__(self, message: str = "Authentication required", code: str = "UNAUTHORIZED"):
        super().__init__(code=code, message=message, status_code=401)


class ForbiddenError(AppError):
    def __init__(self, message: str = "Insufficient permissions", code: str = "FORBIDDEN"):
        super().__init__(code=code, message=message, status_code=403)


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found", code: str = "NOT_FOUND"):
        super().__init__(code=code, message=message, status_code=404)


class ConflictError(AppError):
    def __init__(self, message: str = "Resource conflict", code: str = "CONFLICT"):
        super().__init__(code=code, message=message, status_code=409)


class ValidationAppError(AppError):
    def __init__(
        self,
        message: str = "Validation failed",
        code: str = "VALIDATION_ERROR",
        details: list[dict[str, Any]] | None = None,
    ):
        super().__init__(code=code, message=message, status_code=422, details=details)


class RateLimitError(AppError):
    def __init__(self, message: str = "Rate limit exceeded", code: str = "RATE_LIMITED"):
        super().__init__(code=code, message=message, status_code=429)


class ExternalProviderError(AppError):
    def __init__(
        self,
        message: str = "External provider error",
        code: str = "EXTERNAL_PROVIDER_ERROR",
        details: list[dict[str, Any]] | None = None,
    ):
        super().__init__(code=code, message=message, status_code=502, details=details)


class IntegrationNotConfiguredError(AppError):
    def __init__(
        self,
        integration: str,
        message: str | None = None,
        code: str = "INTEGRATION_NOT_CONFIGURED",
    ):
        msg = message or f"{integration} is not configured on this server."
        super().__init__(code=code, message=msg, status_code=503)
