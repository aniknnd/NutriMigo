from __future__ import annotations

import sqlite3
import threading
import time
from collections import defaultdict, deque

from app.core.config import get_settings
from app.core.exceptions import RateLimitError
from app.database.sqlite_utils import ensure_private_directory


class InMemoryRateLimiter:
    """Thread-safe fallback limiter used only for :memory: test databases."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: int = 60) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            dq = self._buckets[key]
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                raise RateLimitError(
                    f"Rate limit exceeded ({limit} requests per {window_seconds}s)."
                )
            dq.append(now)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


_memory_limiter = InMemoryRateLimiter()
_last_cleanup_ts = 0.0
_CLEANUP_INTERVAL_S = 300.0
_write_lock = threading.Lock()


def check_rate_limit(key: str, limit: int, window_seconds: int = 60) -> None:
    """Persistent SQLite-backed fixed-window rate limiter with expiry & periodic cleanup.

    No Redis required. Avoids excessive cleanup writes by pruning expired rows
    at most once every 5 minutes.
    """
    global _last_cleanup_ts
    settings = get_settings()
    if not settings.security:
        return

    db_path = settings.resolved_sqlite_path
    if str(db_path) == ":memory:":
        _memory_limiter.check(key, limit, window_seconds)
        return

    now = int(time.time())
    window_id = now // window_seconds
    bucket_key = f"{key}:{window_id}"
    expires_at = (window_id + 2) * window_seconds

    try:
        with _write_lock:
            ensure_private_directory(db_path.parent)
            conn = sqlite3.connect(str(db_path), timeout=min(5.0, settings.sqlite_busy_timeout_ms / 1000.0))
            try:
                conn.execute("PRAGMA busy_timeout=5000;")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS rate_limit_entries (
                        bucket_key VARCHAR(255) PRIMARY KEY,
                        count INTEGER NOT NULL,
                        expires_at INTEGER NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    INSERT INTO rate_limit_entries (bucket_key, count, expires_at)
                    VALUES (?, 1, ?)
                    ON CONFLICT(bucket_key) DO UPDATE SET count = count + 1;
                    """,
                    (bucket_key, expires_at),
                )
                row = conn.execute(
                    "SELECT count FROM rate_limit_entries WHERE bucket_key = ?;",
                    (bucket_key,),
                ).fetchone()
                if now - _last_cleanup_ts >= _CLEANUP_INTERVAL_S:
                    conn.execute("DELETE FROM rate_limit_entries WHERE expires_at < ?;", (now,))
                    _last_cleanup_ts = float(now)
                conn.commit()
            finally:
                conn.close()

        count = int(row[0]) if row else 1
        if count > limit:
            raise RateLimitError(
                f"Rate limit exceeded ({limit} requests per {window_seconds}s)."
            )
    except RateLimitError:
        raise
    except sqlite3.OperationalError:
        # On transient lock contention during burst traffic, fall back gracefully to in-memory
        _memory_limiter.check(key, limit, window_seconds)


def reset_in_memory_limiter() -> None:
    _memory_limiter.reset()
