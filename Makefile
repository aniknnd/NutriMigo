.PHONY: install migrate seed bootstrap-admin run backup test lint verify-routes

install:
	uv pip install --python .venv/bin/python -e ".[dev]"

migrate:
	.venv/bin/alembic upgrade head

seed:
	.venv/bin/python scripts/seed_database.py

bootstrap-admin:
	.venv/bin/python scripts/bootstrap_admin.py

run:
	.venv/bin/uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

backup:
	.venv/bin/python scripts/backup_sqlite.py

test:
	.venv/bin/pytest -v

lint:
	.venv/bin/ruff check app tests scripts

verify-routes:
	.venv/bin/python scripts/verify_routes.py
