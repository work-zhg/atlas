"""连库：引擎、会话、几种列类型。各服务的 db/session.py、db/types.py 都用这里的。

★ 事务在处理函数返回以后、响应发出之前提交（依赖用 scope="function"）：客户端拿到 200 时
  库里已经写好。
"""

from __future__ import annotations

import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from atlas_appconfig.db import JSONType as JSONTypeNullable
from atlas_appconfig.db import UTCDateTime as StrictUTCDateTime
from atlas_appconfig.db import UUIDType, affected
from sqlalchemy import event
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import Dialect
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from .metrics import watch_engine
from .settings import ServiceSettings

__all__ = [
    "JSONType",
    "JSONTypeNullable",
    "Sessions",
    "UTCDateTime",
    "UUIDType",
    "affected",
    "make_engine",
    "make_sessions",
    "transaction",
]

Sessions = async_sessionmaker[AsyncSession]

#: 一个连接最多活多久。换口令时旧账号的连接最迟这么久自己收完
MAX_CONNECTION_AGE_S = 1800

#: 结构化列。PG 用 JSONB，其余用标准 JSON
JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


class UTCDateTime(StrictUTCDateTime):
    """进出这一层的时间一律是带时区的 UTC；没带时区的按 UTC 理解。

    ★ 不猜本地时区：那样同一份代码在不同机器上结果不同。
    """

    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return super().process_bind_param(value, dialect)


def make_engine(settings: ServiceSettings, url: str, **options: Any) -> AsyncEngine:
    """长期开着的连接池。

    ★ 每次新建连接时才读账号口令（ServiceSettings.database_login）：换口令不用重启。启动时记住的话，
      口令一换，之后新建的连接全部失败。
    """
    engine = create_async_engine(
        url,
        **{
            "pool_pre_ping": True,
            "pool_recycle": MAX_CONNECTION_AGE_S,
            "hide_parameters": True,  # 报错里不带 SQL 的参数值：可能是用户的内容
            **options,
        },
    )

    @event.listens_for(engine.sync_engine, "do_connect")
    def _login(_dialect: Any, _record: Any, _args: Any, params: dict[str, Any]) -> None:
        login = settings.database_login()
        if login is not None:
            params["user"] = login.user
            params["password"] = login.password.get_secret_value()
        if engine.dialect.driver == "asyncpg":
            # 库里看得到每个连接是谁的（pg_stat_activity）：换口令时要知道哪个副本还没换过来
            params["server_settings"] = {
                "application_name": f"{settings.config_name}@{socket.gethostname()}"[:63],
                **params.get("server_settings", {}),
            }

    watch_engine(engine)
    return engine


def make_sessions(engine: AsyncEngine) -> Sessions:
    return async_sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def transaction(sessions: Sessions) -> AsyncIterator[AsyncSession]:
    """一个事务：正常结束就提交，异常回滚。中途自己提交过也可以。

    async def get_session() -> AsyncIterator[AsyncSession]:      # 一个请求一个事务
        async with transaction(get_sessionmaker()) as session:
            yield session
    """
    async with sessions() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
