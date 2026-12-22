# Database Architecture Report — SQLite 3 Exclusive (v1)

## Decision Summary

NutriMigo v1 uses **SQLite 3 exclusively** via Python's stdlib `sqlite3` driver (wrapped by `aiosqlite` for non-blocking FastAPI integration), SQLAlchemy 2.x, and Alembic.

Removed completely:
- PostgreSQL drivers (`psycopg`, `psycopg-binary`, `asyncpg`)
- Redis (`redis`)
- Celery (`celery`, `amqp`, `kombu`, `billiard`, `vine`)

## Configuration & File Location

- Default database file: `<project_root>/data/nutrimigo.db` (always resolved to an **absolute path** via `Settings.resolved_sqlite_path`).
- Accepts `DATABASE_URL=sqlite:///absolute/path/to/data/nutrimigo.db` (non-SQLite schemes raise `ValueError`).
- Directory permissions: `0o700` on `data/`, `storage/`, and `backups/`; `0o600` on database and backup files.
- `PRAGMA foreign_keys=ON;` and `PRAGMA busy_timeout=30000;` are set on every SQLAlchemy connection.
- `PRAGMA journal_mode=WAL;` is initialized safely **once during setup** (`initialize_sqlite_database()`), not on every request.

## Concurrency & Lock Handling

- Transactions are kept short; no DB transaction is held open during OpenRouter HTTP requests or image processing.
- `retry_on_sqlite_lock()` retries **only** transient `SQLITE_BUSY` / `SQLITE_LOCKED` errors with bounded exponential backoff. Arbitrary SQL errors are never retried.
- Uploaded meal images are stored on private filesystem storage (`storage/`), never as SQLite BLOBs.

## Persistent Rate Limiting (No Redis)

- Stored in the `rate_limit_entries` SQLite table (migration `3db9dcb2f387`).
- Fixed-window counters with expiration and lazy cleanup at most once every 5 minutes.
- Separate limits for general requests, auth/login, password reset, AI endpoints, and uploads.

## Backups & Restore

- Script: `scripts/backup_sqlite.py` using SQLite's **Online Backup API** (`sqlite3.Connection.backup()`), which is WAL-safe.
- Runs `PRAGMA integrity_check` on both backup output and restored target.
- Supports optional Fernet encryption via `BACKUP_ENCRYPTION_KEY`.
- Prunes backups older than `BACKUP_RETENTION_DAYS` (default `14`).
- Nginx explicitly denies HTTP access to `*.db`, `*.sqlite`, `*.wal`, `*.shm`, and `*.enc`.

## Limitations & Future PostgreSQL Migration Notes

- SQLite allows **one writer at a time**; write-heavy multi-instance scaling will eventually require migrating to PostgreSQL.
- SQLAlchemy models use database-agnostic `JSON`, `Uuid`, `Numeric`, and `DateTime(timezone=True)` types and Alembic migrations to keep future migration straightforward.
- Migration to PostgreSQL is **not** guaranteed to be zero-effort: data migration, timezone semantics, numeric precision, and concurrency locking will need explicit verification at that time.
