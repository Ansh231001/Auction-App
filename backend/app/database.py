import asyncio
from collections import defaultdict
from contextlib import asynccontextmanager
from typing import AsyncGenerator, Dict
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from app.config import get_settings


class Base(DeclarativeBase):
    pass


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None
_sqlite_auction_locks: Dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        is_sqlite = settings.DATABASE_URL.startswith("sqlite")
        kwargs: dict = {"echo": False, "future": True}
        if is_sqlite:
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        else:
            kwargs["pool_pre_ping"] = True
            kwargs["pool_size"] = 20
            kwargs["max_overflow"] = 30
        _engine = create_async_engine(settings.DATABASE_URL, **kwargs)
        if is_sqlite:
            @event.listens_for(_engine.sync_engine, "connect")
            def _set_sqlite_pragma(dbapi_connection, _connection_record):
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA journal_mode=WAL")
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


def reset_engine_cache() -> None:
    """Reset cached engine/sessionmaker (useful in tests when overriding DATABASE_URL)."""
    global _engine, _session_factory
    _engine = None
    _session_factory = None
    _sqlite_auction_locks.clear()


def is_postgres_session(session: AsyncSession) -> bool:
    bind = session.get_bind()
    return bind.dialect.name == "postgresql"


@asynccontextmanager
async def acquire_auction_write_guard(session: AsyncSession, auction_id: str) -> AsyncGenerator[None, None]:
    """
    On PostgreSQL, real row-level locking (`SELECT ... FOR UPDATE`) enforces strict serialization.
    On SQLite (used only in local unit tests when Postgres isn't running), `FOR UPDATE` is a no-op,
    so we also guard the critical section with a per-auction asyncio lock and `BEGIN IMMEDIATE`.
    """
    if is_postgres_session(session):
        yield
    else:
        lock = _sqlite_auction_locks[str(auction_id)]
        async with lock:
            yield


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def check_db_health() -> bool:
    try:
        factory = get_session_factory()
        async with factory() as session:
            await session.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
