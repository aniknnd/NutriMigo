from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from httpx import AsyncClient

from app.core.config import Settings
from app.core.exceptions import RateLimitError
from app.core.rate_limiter import check_rate_limit
from app.database.sqlite_utils import (
    initialize_sqlite_database,
    is_sqlite_lock_error,
    retry_on_sqlite_lock,
    run_integrity_check,
)
from scripts.backup_sqlite import create_sqlite_backup, restore_sqlite_backup


def test_absolute_path_and_sqlite_only_enforcement():
    s = Settings(database_url="")
    assert s.resolved_sqlite_path.is_absolute()
    assert s.resolved_sqlite_path.name == "nutrimigo.db"
    assert s.resolved_sqlite_path.parent.name == "data"

    with pytest.raises(ValueError, match="SQLite 3 exclusively"):
        _ = Settings(database_url="postgresql://user:pass@localhost/db").resolved_sqlite_path

    with pytest.raises(ValueError, match="SECURITY cannot be false"):
        Settings(
            app_env="production",
            app_debug=False,
            security=False,
            email_provider="smtp",
            secret_key="a" * 64,
            jwt_secret_key="b" * 64,
        )


def test_sqlite_wal_fk_busy_timeout_and_permissions(tmp_path: Path):
    db_file = tmp_path / "private_data" / "nutrimigo.db"
    info = initialize_sqlite_database(db_file, busy_timeout_ms=30000, wal_mode=True)
    assert info["journal_mode"] == "wal"
    assert info["foreign_keys"] == 1
    assert info["busy_timeout"] == 30000

    dir_mode = db_file.parent.stat().st_mode & 0o777
    assert dir_mode == 0o700

    ok, msg = run_integrity_check(db_file)
    assert ok is True
    assert msg == "ok"


def test_online_backup_and_encrypted_restore(tmp_path: Path):
    src_db = tmp_path / "data" / "src.db"
    initialize_sqlite_database(src_db)
    conn = sqlite3.connect(str(src_db))
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL);")
    conn.execute("INSERT INTO items (name) VALUES ('Oats'), ('Broccoli');")
    conn.commit()
    conn.close()

    backup_dir = tmp_path / "backups"
    # Plain backup & restore
    plain_bk = create_sqlite_backup(src_db, backup_dir, retention_days=14)
    assert plain_bk.exists()
    restored_plain = tmp_path / "restored" / "plain.db"
    restore_sqlite_backup(plain_bk, restored_plain)
    rc = sqlite3.connect(str(restored_plain))
    rows = rc.execute("SELECT name FROM items ORDER BY id;").fetchall()
    rc.close()
    assert [r[0] for r in rows] == ["Oats", "Broccoli"]

    # Encrypted backup & restore
    key = Fernet.generate_key().decode("utf-8")
    enc_bk = create_sqlite_backup(src_db, backup_dir, retention_days=14, encryption_key=key)
    assert enc_bk.suffix == ".enc"
    restored_enc = tmp_path / "restored" / "enc.db"
    restore_sqlite_backup(enc_bk, restored_enc, encryption_key=key)
    rc2 = sqlite3.connect(str(restored_enc))
    rows2 = rc2.execute("SELECT name FROM items ORDER BY id;").fetchall()
    rc2.close()
    assert [r[0] for r in rows2] == ["Oats", "Broccoli"]


@pytest.mark.asyncio
async def test_retry_only_on_sqlite_lock_errors():
    calls = 0

    async def flaky_lock():
        nonlocal calls
        calls += 1
        if calls < 3:
            raise sqlite3.OperationalError("database is locked")
        return "ok"

    result = await retry_on_sqlite_lock(flaky_lock, max_retries=4, base_delay_s=0.005)
    assert result == "ok"
    assert calls == 3

    # Non-lock error must NOT be retried
    non_lock_calls = 0

    async def bad_sql():
        nonlocal non_lock_calls
        non_lock_calls += 1
        raise sqlite3.OperationalError("no such table: missing_tbl")

    with pytest.raises(sqlite3.OperationalError):
        await retry_on_sqlite_lock(bad_sql, max_retries=3, base_delay_s=0.005)
    assert non_lock_calls == 1
    assert is_sqlite_lock_error(sqlite3.OperationalError("database is busy")) is True
    assert is_sqlite_lock_error(ValueError("random")) is False


def test_persistent_sqlite_rate_limiter(monkeypatch, tmp_path: Path):
    db_file = tmp_path / "rl.db"
    initialize_sqlite_database(db_file)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.resolve()}")
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        check_rate_limit("login:1.2.3.4", limit=2, window_seconds=60)
        check_rate_limit("login:1.2.3.4", limit=2, window_seconds=60)
        with pytest.raises(RateLimitError):
            check_rate_limit("login:1.2.3.4", limit=2, window_seconds=60)
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_concurrent_read_requests(client: AsyncClient):
    async def read_once():
        return await client.get("/health/ready")

    responses = await asyncio.gather(*[read_once() for _ in range(10)])
    assert all(r.status_code == 200 for r in responses)
    assert all(r.json()["data"]["database"]["journal_mode"] == "wal" for r in responses)
