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

MAX_CONNECTION_AGE_S = 1800

JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


class UTCDateTime(StrictUTCDateTime):
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return super().process_bind_param(value, dialect)


def make_engine(settings: ServiceSettings, url: str, **options: Any) -> AsyncEngine:
    engine = create_async_engine(
        url,
        **{
            "pool_pre_ping": True,
            "pool_recycle": MAX_CONNECTION_AGE_S,
            "hide_parameters": True,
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
    async with sessions() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
