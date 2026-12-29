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
from atlas_base import dump_all, dump_text, load_all, load_text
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
    "SpokenJSON",
    "SpokenText",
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


class SpokenJSON(sa.TypeDecorator[Any]):
    impl = JSONType
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Dialect) -> Any:
        return dump_all(value)

    def process_result_value(self, value: Any, dialect: Dialect) -> Any:
        return load_all(value)

    def coerce_compared_value(self, op: Any, value: Any) -> Any:
        return self.impl_instance.coerce_compared_value(op, value)


class UTCDateTime(StrictUTCDateTime):
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return super().process_bind_param(value, dialect)


class SpokenText:
    def __init__(self, plain: str, saved: str, *, most: int = 2000) -> None:
        self._plain, self._saved, self._most = plain, saved, most

    def __get__(self, row: Any, owner: type) -> Any:
        if row is None:
            return self
        return load_text(getattr(row, self._saved), getattr(row, self._plain))

    def __set__(self, row: Any, words: str | None) -> None:
        setattr(row, self._plain, None if words is None else words[: self._most])
        setattr(row, self._saved, dump_text(words))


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
