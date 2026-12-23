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

    ★ 接口里用 scope="function"（api/deps.py）：提交在响应发出之前。默认的 request 作用域会在
      响应之后才提交，写完立刻读的调用方（Atlas 建智能体后马上取 Key）就会读不到。
    """
    from ..notify import ConfigNotifier

    async with transaction(get_sessionmaker()) as session:
        yield session
        await ConfigNotifier.flush(session)
