from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings
from app.database.sqlite_utils import initialize_sqlite_database

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        db_path = settings.resolved_sqlite_path
        # Safely initialize WAL mode & directory permissions once during engine creation
        initialize_sqlite_database(
            db_path=db_path,
            busy_timeout_ms=settings.sqlite_busy_timeout_ms,
            wal_mode=settings.sqlite_wal_mode,
        )

        url = settings.async_database_url
        _engine = create_async_engine(
            url,
            echo=settings.db_echo,
            future=True,
            connect_args={"timeout": settings.sqlite_busy_timeout_ms / 1000.0},
        )

        # Enforce foreign keys and busy timeout on every new connection (do NOT flip WAL per request)
        busy_ms = int(settings.sqlite_busy_timeout_ms)

        @event.listens_for(_engine.sync_engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute(f"PRAGMA busy_timeout={busy_ms};")
            cursor.close()

    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def dispose_engine() -> None:
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None
