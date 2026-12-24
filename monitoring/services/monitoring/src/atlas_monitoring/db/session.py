"""数据库会话。

★ 没有「一个请求一个事务」：查分析库、问 Prometheus、发通知前后各记一次状态，每个领域方法自己开
  短事务，不让一个事务横跨外部调用。
"""

from __future__ import annotations

from functools import lru_cache

from atlas_servicekit import Sessions, make_engine, make_sessions
from sqlalchemy.ext.asyncio import AsyncEngine

from ..settings import get_settings

__all__ = ["Sessions", "get_engine", "get_sessionmaker"]


@lru_cache
def get_engine() -> AsyncEngine:
    settings = get_settings()
    return make_engine(settings, settings.database_url)


@lru_cache
def get_sessionmaker() -> Sessions:
    return make_sessions(get_engine())
