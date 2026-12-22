# API Completeness Report

Generated from verified execution of `scripts/verify_routes.py`, `alembic`, `pytest`, and `ruff`.

## Summary

| Metric | Value |
|---|---|
| Required endpoints (`docs/API_REQUIREMENTS.yaml`) | 134 |
| Matched in FastAPI OpenAPI (`/openapi.json`) | 134 |
| Missing endpoints | 0 |
| Database SQLAlchemy models | 53 |
| Alembic initial revision | `50915387037d` |
| Alembic upgrade/downgrade/upgrade check (SQLite) | PASS |
| PostgreSQL live migration check | BLOCKED (Docker/PostgreSQL not installed in this environment) |
| Redis live check | BLOCKED (Redis not installed in this environment; in-memory rate limiter fallback verified) |
| Automated tests (`pytest -v`) | 30/30 PASS |
| Ruff lint (`ruff check app tests scripts`) | PASS (after final fix) |

## External Integration Status

| Integration | Status | Notes |
|---|---|---|
| OpenRouter Text Model (`OPENROUTER_TEXT_MODEL`) | Implemented, credentials not configured | Returns HTTP `503 INTEGRATION_NOT_CONFIGURED` when unset. Mock transport tests pass. |
| OpenRouter Vision Model (`OPENROUTER_VISION_MODEL`) | Implemented, credentials not configured | Returns HTTP `503 INTEGRATION_NOT_CONFIGURED` when unset. Mock transport tests pass. Includes `verify_vision_model_supports_images()` helper checking `architecture.input_modalities`. |
| USDA FoodData Central (`USDA_API_KEY`) | Implemented, credentials not configured | Client adapter in `app/nutrition/data_sources.py`. Import returns HTTP `503` when unset. |
| Email Provider (`EMAIL_PROVIDER`) | SMTP delivery implemented, credentials not configured | Production requires SMTP with STARTTLS or SSL; development capture remains available outside production. |
| Google Play Developer API (`subscriptionsv2.get` & RTDN) | Implemented, credentials not configured | Returns HTTP `503` without granting Premium when unset. Spoofed RTDN webhook rejected with HTTP `401`. |

## Key Endpoint Groups Verified

| Module | Endpoints | OpenAPI Status | Test Status |
|---|---|---|---|
| Health (`/health/*`) | 2 | 2/2 matched | PASS |
| Auth (`/api/v1/auth/*`) | 11 | 11/11 matched | PASS (lifecycle, rotation, one-time password reset, reuse rejection, non-enumeration) |
| Profile & Goals (`/api/v1/profile/*`) | 6 | 6/6 matched | PASS |
| Conditions, Meds, Allergies, Consents | 15 | 15/15 matched | PASS (incl. cross-user isolation) |
| Foods, Recipes, Nutrition | 10 | 10/10 matched | PASS (deterministic calculator & targets) |
| Uploads & AI Meal Scanner | 6 | 6/6 matched | PASS (valid/invalid upload, 503 when unconfigured) |
| Meal Diary | 10 | 10/10 matched | PASS (CRUD, snapshot, cross-user isolation) |
| Diet Planner | 9 | 9/9 matched | PASS (allergy exclusion, shopping list) |
| AI Assistant | 5 | 5/5 matched | PASS (safety escalation, 503 when unconfigured) |
| Health Tracking | 12 | 12/12 matched | PASS |
| Reports | 3 | 3/3 matched | PASS |
| Subscriptions & RTDN Webhook | 5 | 5/5 matched | PASS (503 unconfigured, 401 spoofed webhook) |
| Usage & Privacy (Export/Deletion) | 5 | 5/5 matched | PASS |
| Admin (RBAC, Rules, AI, Analytics, Audit) | 35 | 35/35 matched | PASS (dashboard login, 403 non-admin, rule review workflow) |

## Known Limitations

- PostgreSQL and Redis servers are not installed on the local host, so migrations and API tests were verified against async SQLite (`aiosqlite`) and the in-memory rate-limiter fallback. Run `docker compose up -d --build` and `alembic upgrade head` in a Docker-capable environment to verify against live PostgreSQL 16 and Redis 7.
- Live OpenRouter, USDA FoodData Central, SMTP/email, and Google Play Developer API calls require real credentials.
- Medical nutrition rules are seeded/modeled as `clinically_approved=False` draft references pending formal clinical reviewer sign-off before production launch.
