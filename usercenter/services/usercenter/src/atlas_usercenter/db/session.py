from __future__ import annotations

from collections.abc import AsyncIterator
from functools import lru_cache

from atlas_servicekit import Sessions, make_engine, make_sessions, transaction
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from ..kernel import tenancy  # noqa: F401  注册租户自动过滤（do_orm_execute / before_flush）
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
    """FastAPI 依赖：一个请求一个事务，异常回滚。

    ★ 保护规则（至少一名超级管理员 / Owner）在同一事务里校验，失败抛错即整体回滚。
    """
    async with transaction(get_sessionmaker()) as session:
        yield session
