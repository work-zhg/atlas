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
    """FastAPI 依赖（管理 / 内部接口）：一个请求一个事务，异常回滚。

    ★ 数据面不用它：转发可能持续很久（工具调用），事务不能跨着转发开着 ——
      工具调用（invocation/service.py）读目录、认 Key 各开一个短会话，转发上游时不占连接。
    """
    async with transaction(get_sessionmaker()) as session:
        yield session
