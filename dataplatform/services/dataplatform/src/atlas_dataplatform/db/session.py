"""数据库会话。

★ 没有「一个请求一个事务」：服务和执行器都要在长时间的外部调用前后各记一次状态，每个领域方法自己
  开短事务，不让一个事务横跨分析库的调用。
"""

from __future__ import annotations

from functools import lru_cache

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ..settings import get_settings

__all__ = ["Sessions", "get_engine", "get_sessionmaker"]

Sessions = async_sessionmaker[AsyncSession]


@lru_cache
def get_engine() -> AsyncEngine:
    return create_async_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache
def get_sessionmaker() -> Sessions:
    return async_sessionmaker(get_engine(), expire_on_commit=False)
