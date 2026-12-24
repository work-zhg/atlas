"""数据库会话。

★ 每个领域方法自己开短事务：不让一个事务横跨日志库的查询。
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
