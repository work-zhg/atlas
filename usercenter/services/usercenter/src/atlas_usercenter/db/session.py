from __future__ import annotations

from collections.abc import AsyncIterator
from functools import lru_cache

from atlas_servicekit import Sessions, make_engine, make_sessions, transaction
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from ..kernel import tenancy  # noqa: F401
from ..settings import get_settings

__all__ = ["get_engine", "get_session", "get_sessionmaker"]


@lru_cache
def get_engine() -> AsyncEngine:
    settings = get_settings()
    return make_engine(
        settings,
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout_s,
    )


@lru_cache
def get_sessionmaker() -> Sessions:
    return make_sessions(get_engine())


async def get_session() -> AsyncIterator[AsyncSession]:
    async with transaction(get_sessionmaker()) as session:
        yield session
