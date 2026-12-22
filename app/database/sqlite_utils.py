from __future__ import annotations

import asyncio
import contextlib
import os
import sqlite3
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, TypeVar

from sqlalchemy.exc import OperationalError

from app.core.logging import get_logger

logger = get_logger("sqlite")
T = TypeVar("T")

SQLITE_LOCK_TOKENS = ("database is locked", "database is busy", "database table is locked")


def is_sqlite_lock_error(exc: BaseException) -> bool:
    """Return True strictly for transient SQLITE_BUSY / SQLITE_LOCKED errors."""
    if isinstance(exc, sqlite3.OperationalError):
        msg = str(exc).lower()
        return any(tok in msg for tok in SQLITE_LOCK_TOKENS)
    if isinstance(exc, OperationalError):
        orig = getattr(exc, "orig", None)
        msg = f"{exc} {orig or ''}".lower()
        return any(tok in msg for tok in SQLITE_LOCK_TOKENS)
    return False


def ensure_private_directory(path: Path) -> None:
    """Create directory if missing and apply restrictive 0o700 permissions on POSIX."""
    path.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(path, 0o700)


def initialize_sqlite_database(db_path: Path, busy_timeout_ms: int = 30000, wal_mode: bool = True) -> dict[str, Any]:
    """Safely initialize SQLite database directory permissions, WAL mode, FK enforcement, and busy timeout."""
    if str(db_path) == ":memory:":
        return {"path": ":memory:", "journal_mode": "memory", "foreign_keys": 1, "busy_timeout": busy_timeout_ms}

    ensure_private_directory(db_path.parent)
    conn = sqlite3.connect(str(db_path), timeout=busy_timeout_ms / 1000.0)
    try:
        conn.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)};")
        conn.execute("PRAGMA foreign_keys=ON;")
        if wal_mode:
            mode_row = conn.execute("PRAGMA journal_mode=WAL;").fetchone()
            journal_mode = mode_row[0] if mode_row else "unknown"
        else:
            mode_row = conn.execute("PRAGMA journal_mode;").fetchone()
            journal_mode = mode_row[0] if mode_row else "unknown"
        fk_row = conn.execute("PRAGMA foreign_keys;").fetchone()
        timeout_row = conn.execute("PRAGMA busy_timeout;").fetchone()
        conn.commit()
    finally:
        conn.close()

    with contextlib.suppress(OSError):
        os.chmod(db_path, 0o600)

    info = {
        "path": str(db_path),
        "journal_mode": str(journal_mode).lower(),
        "foreign_keys": int(fk_row[0]) if fk_row else 0,
        "busy_timeout": int(timeout_row[0]) if timeout_row else 0,
    }
    logger.info("sqlite_initialized", **info)
    return info


def run_integrity_check(db_path: Path) -> tuple[bool, str]:
    """Run SQLite PRAGMA integrity_check and return (is_ok, message)."""
    if not db_path.exists():
        return False, f"Database file not found: {db_path}"
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    try:
        rows = conn.execute("PRAGMA integrity_check;").fetchall()
        messages = [r[0] for r in rows]
        if messages == ["ok"]:
            return True, "ok"
        return False, "; ".join(messages)
    finally:
        conn.close()


async def retry_on_sqlite_lock[T](
    fn: Callable[[], Awaitable[T]],
    *,
    max_retries: int = 5,
    base_delay_s: float = 0.05,
) -> T:
    """Bounded exponential-backoff retry strictly for SQLITE_BUSY / SQLITE_LOCKED."""
    attempt = 0
    while True:
        try:
            return await fn()
        except Exception as exc:
            if not is_sqlite_lock_error(exc) or attempt >= max_retries:
                raise
            attempt += 1
            delay = base_delay_s * (2 ** (attempt - 1))
            logger.warning("sqlite_lock_retry", attempt=attempt, delay_s=delay)
            await asyncio.sleep(delay)
