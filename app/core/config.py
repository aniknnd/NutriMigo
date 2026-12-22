from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import EmailStr, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SQLITE_PATH = (PROJECT_ROOT / "data" / "nutrimigo.db").resolve()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "AI Health Companion API"
    app_env: str = "development"
    app_debug: bool = False
    api_v1_prefix: str = "/api/v1"
    app_domain: str = "api.yourdomain.com"

    # Centralized Security toggle (must be True in production)
    security: bool = True

    # Security secrets
    secret_key: str = "dev-only-secret-key-change-in-production-0123456789abcdef"
    jwt_secret_key: str = "dev-only-jwt-secret-key-change-in-production-0123456789abcdef"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 30
    email_verification_expire_hours: int = 24
    password_reset_expire_minutes: int = 60

    # Initial administrator account (provisioned explicitly with scripts/bootstrap_admin.py)
    admin_username: str = "admin"
    admin_email: EmailStr | None = None
    admin_password: SecretStr | None = None

    # Exclusive SQLite 3 Database
    database_url: str = ""
    sqlite_db_path: str = ""
    sqlite_busy_timeout_ms: int = Field(default=30000, ge=1000, le=120000)
    sqlite_wal_mode: bool = True
    sqlite_lock_max_retries: int = Field(default=5, ge=0, le=20)
    db_echo: bool = False

    # Backups
    backup_dir: str = str((PROJECT_ROOT / "backups").resolve())
    backup_retention_days: int = Field(default=14, ge=1, le=365)
    backup_encryption_key: str | None = None

    # CORS
    cors_origins: str = "http://localhost:3000,http://localhost:8080"

    # SQLite-backed Rate Limiting policies
    rate_limit_requests_per_minute: int = 120
    auth_rate_limit_per_minute: int = 20
    password_reset_rate_limit_per_minute: int = 5
    ai_rate_limit_per_minute: int = 15
    upload_rate_limit_per_minute: int = 20

    # Email
    email_provider: str = "dev_capture"
    email_api_key: str | None = None
    email_from: str = "noreply@yourdomain.com"
    email_smtp_host: str | None = None
    email_smtp_port: int = 587
    email_smtp_username: str | None = None
    email_smtp_password: SecretStr | None = None
    email_smtp_use_tls: bool = True
    email_smtp_use_ssl: bool = False
    email_smtp_timeout_seconds: float = Field(default=10, gt=0, le=60)

    # OpenRouter (Exclusive AI Gateway for v1)
    openrouter_api_key: str | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_text_model: str | None = None
    openrouter_vision_model: str | None = None
    openrouter_app_url: str = "https://yourdomain.com"
    openrouter_app_title: str = "AI Health Companion"
    openrouter_timeout_seconds: float = 45.0
    openrouter_max_retries: int = 2
    openrouter_text_max_tokens: int = Field(default=512, ge=64, le=4096)
    openrouter_vision_max_tokens: int = Field(default=700, ge=128, le=4096)
    openrouter_assistant_max_history_messages: int = Field(default=6, ge=1, le=20)
    openrouter_daily_user_limit_free: int = 10
    openrouter_daily_user_limit_premium: int = 100
    openrouter_monthly_user_limit_free: int = 150
    openrouter_monthly_user_limit_premium: int = 2000
    openrouter_monthly_global_cost_limit_usd: float = 500.0
    openrouter_model_pricing_json: str = "{}"

    # USDA FoodData Central
    usda_api_key: str | None = None
    usda_base_url: str = "https://api.nal.usda.gov/fdc/v1"

    # Private File Storage
    storage_backend: str = "local"
    storage_path: str = str((PROJECT_ROOT / "storage").resolve())
    max_upload_size_bytes: int = 10 * 1024 * 1024  # 10 MB

    # Google Play Billing
    google_play_package_name: str | None = None
    google_play_service_account_json: str | None = None
    google_play_topic_name: str | None = None
    google_play_rtdn_verification_token: str | None = None

    # Observability
    sentry_dsn: str | None = None
    log_level: str = "INFO"

    # Pagination
    default_page_size: int = Field(default=20, ge=1, le=100)
    max_page_size: int = Field(default=100, ge=1, le=500)

    @property
    def resolved_sqlite_path(self) -> Path:
        """Return an absolute Path to the SQLite database file, independent of cwd."""
        raw_url = (self.database_url or "").strip()
        if raw_url:
            if not raw_url.startswith("sqlite"):
                raise ValueError(
                    "NutriMigo v1 requires SQLite 3 exclusively. "
                    f"Unsupported DATABASE_URL scheme: {raw_url.split(':', 1)[0]}"
                )
            for prefix in ("sqlite+aiosqlite:///", "sqlite:///"):
                if raw_url.startswith(prefix):
                    path_str = raw_url[len(prefix) :]
                    if path_str == ":memory:":
                        return Path(":memory:")
                    p = Path(path_str)
                    return p if p.is_absolute() else (PROJECT_ROOT / p).resolve()
        if self.sqlite_db_path.strip():
            p = Path(self.sqlite_db_path.strip())
            return p if p.is_absolute() else (PROJECT_ROOT / p).resolve()
        return DEFAULT_SQLITE_PATH

    @property
    def sync_database_url(self) -> str:
        p = self.resolved_sqlite_path
        if str(p) == ":memory:":
            return "sqlite:///:memory:"
        return f"sqlite:///{p.resolve()}"

    @property
    def async_database_url(self) -> str:
        p = self.resolved_sqlite_path
        if str(p) == ":memory:":
            return "sqlite+aiosqlite:///:memory:"
        return f"sqlite+aiosqlite:///{p.resolve()}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def resolved_admin_email(self) -> str:
        if self.admin_email and self.admin_email.strip():
            return str(self.admin_email).strip().lower()
        return f"{self.admin_username.strip().lower()}@example.com"

    @property
    def openrouter_configured(self) -> bool:
        return bool(self.openrouter_api_key and self.openrouter_api_key.strip())

    @property
    def openrouter_text_configured(self) -> bool:
        return self.openrouter_configured and bool(
            self.openrouter_text_model and self.openrouter_text_model.strip()
        )

    @property
    def openrouter_vision_configured(self) -> bool:
        return self.openrouter_configured and bool(
            self.openrouter_vision_model and self.openrouter_vision_model.strip()
        )

    @property
    def google_play_configured(self) -> bool:
        return bool(
            self.google_play_package_name
            and self.google_play_service_account_json
            and self.google_play_package_name.strip()
            and self.google_play_service_account_json.strip()
        )

    @property
    def usda_configured(self) -> bool:
        return bool(self.usda_api_key and self.usda_api_key.strip())

    @property
    def model_pricing(self) -> dict[str, dict[str, float]]:
        try:
            data: Any = json.loads(self.openrouter_model_pricing_json or "{}")
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
        return {}

    @field_validator("openrouter_base_url")
    @classmethod
    def strip_trailing_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @field_validator("admin_email", mode="before")
    @classmethod
    def blank_admin_email_is_unset(cls, value: str | None) -> str | None:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def validate_production_constraints(self) -> Settings:
        if self.admin_password and self.admin_password.get_secret_value():
            password = self.admin_password.get_secret_value()
            if len(password) < 16:
                raise ValueError("ADMIN_PASSWORD must contain at least 16 characters.")
        if self.is_production:
            if not self.security:
                raise ValueError("SECURITY cannot be false in production.")
            if self.email_provider.lower() == "dev_capture":
                raise ValueError("EMAIL_PROVIDER='dev_capture' cannot be enabled in production.")
            if self.email_provider.lower() != "smtp":
                raise ValueError("EMAIL_PROVIDER='smtp' is required for production email delivery.")
            if not (self.email_smtp_use_tls or self.email_smtp_use_ssl):
                raise ValueError("Production SMTP must use STARTTLS or SSL.")
            if self.app_debug:
                raise ValueError("APP_DEBUG must be false in production.")
            if "dev-only" in self.secret_key or "change-me" in self.secret_key:
                raise ValueError("SECRET_KEY must be set to a strong secret in production.")
            if "dev-only" in self.jwt_secret_key or "change-me" in self.jwt_secret_key:
                raise ValueError("JWT_SECRET_KEY must be set to a strong secret in production.")
        if self.email_provider.lower() == "smtp":
            if not self.email_smtp_host:
                raise ValueError("EMAIL_SMTP_HOST is required when EMAIL_PROVIDER='smtp'.")
            has_username = bool(self.email_smtp_username and self.email_smtp_username.strip())
            has_password = bool(
                self.email_smtp_password
                and self.email_smtp_password.get_secret_value()
            )
            if has_username != has_password:
                raise ValueError(
                    "EMAIL_SMTP_USERNAME and EMAIL_SMTP_PASSWORD must be configured together."
                )
            if self.email_smtp_use_tls and self.email_smtp_use_ssl:
                raise ValueError("Choose either SMTP STARTTLS or SMTP SSL, not both.")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
