# NutriMigo — AI Health Companion Backend API (SQLite 3 Only)

Lightweight FastAPI backend and HTML admin dashboard for the AI Health Companion (Type 2 Diabetes, Prediabetes, MASLD, and Combined Diabetes + MASLD).

**Backend only** — uses **SQLite 3** exclusively (no PostgreSQL, MySQL, Redis, or Celery required) and **OpenRouter** as the exclusive v1 AI gateway.

## Local Development

```bash
cp .env.example .env
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/alembic upgrade head
.venv/bin/python scripts/seed_database.py
.venv/bin/uvicorn app.main:app --reload --port 8000
```

- Admin dashboard: `http://127.0.0.1:8000/admin`
- To create the initial super-admin, set a unique password of at least 16 characters in `ADMIN_PASSWORD` and optionally set `ADMIN_EMAIL`, then run `.venv/bin/python scripts/bootstrap_admin.py`. With no email set, the account uses `admin@example.com` as an internal login identifier. Admin password recovery by email is disabled; change `ADMIN_PASSWORD` and rerun the bootstrap script to rotate it. The database stores only the password hash.
- Swagger UI: `http://127.0.0.1:8000/docs`
- Health: `http://127.0.0.1:8000/health/live`, `http://127.0.0.1:8000/health/ready`
- Backup: `.venv/bin/python scripts/backup_sqlite.py`
- Docker: `docker compose up -d --build` (API container only; persistent volumes for `data/`, `storage/`, `backups/`)

## Verification

```bash
.venv/bin/pytest -v
.venv/bin/python scripts/verify_routes.py
.venv/bin/ruff check app tests scripts
```

## Documentation

- [DATABASE_ARCHITECTURE_REPORT.md](docs/DATABASE_ARCHITECTURE_REPORT.md)
- [SECURITY.md](docs/SECURITY.md)
- [OPENROUTER_INTEGRATION.md](docs/OPENROUTER_INTEGRATION.md)
- [API_REQUIREMENTS.yaml](docs/API_REQUIREMENTS.yaml)
- [API_COMPLETENESS_REPORT.md](docs/API_COMPLETENESS_REPORT.md)
