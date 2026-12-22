# Architecture

NutriMigo is implemented as a **modular monolith** using FastAPI, Pydantic v2, SQLAlchemy 2.x (async), Alembic, PostgreSQL (with SQLite portability for local unit/API tests), Redis, Celery, and OpenRouter as the exclusive v1 AI gateway.

## Layers

- `app/main.py` — FastAPI application factory, security headers, request ID middleware, structured error handlers, `/health/live`, `/health/ready`.
- `app/core/` — Configuration (`config.py`), Argon2id/JWT security (`security.py`), RBAC permissions (`permissions.py`), rate limiting (`rate_limiter.py`), typed exceptions (`exceptions.py`), JSON envelope (`responses.py`), structured logging with sensitive-key redaction (`logging.py`).
- `app/models/` — 53 SQLAlchemy tables organized into `auth`, `health`, `food`, `meal`, `diet`, `ai`, `subscription`, and `system`.
- `app/nutrition/` — Deterministic Python calculation engine (`calculator.py`), Mifflin-St Jeor target calculator (`targets.py`), USDA FoodData Central client (`data_sources.py`).
- `app/medical_rules/` — Deterministic condition rule combiner (`engine.py`) and emergency/scope safety guardrails (`safety.py`).
- `app/ai/` — Provider-independent interfaces (`providers/base.py`), OpenRouter async client (`providers/openrouter.py`), Pydantic output schemas (`schemas.py`).
- `app/subscriptions/` — Google Play Developer API `subscriptionsv2.get` adapter (`google_play.py`).
- `app/api/v1/` — 20 domain routers mounted under `/api/v1`.
