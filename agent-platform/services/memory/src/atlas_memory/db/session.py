from __future__ import annotations

from collections.abc import AsyncIterator
from functools import lru_cache

from atlas_servicekit import Sessions, make_engine, make_sessions, transaction
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from ..settings import get_settings

__all__ = ["get_engine", "get_session", "get_sessionmaker"]


@lru_cache
def get_engine() -> AsyncEngine:
    settings = get_settings()
    return make_engine(settings, settings.database_url)


@lru_cache
def get_sessionmaker() -> Sessions:
    return make_sessions(get_engine())


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI 依赖：一个请求一个事务，异常回滚。

    ★ 实例锁（SELECT … FOR UPDATE）就挂在这个事务上：请求结束提交时才释放，所以一次写入
      （删除 + 新增、版本号分配）在锁内、在同一个事务里完成（§3.5）。
    """
    async with transaction(get_sessionmaker()) as session:
        yield session
