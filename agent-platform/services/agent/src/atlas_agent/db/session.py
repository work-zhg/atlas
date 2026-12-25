from __future__ import annotations

import json
from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Annotated, Any

from atlas_servicekit import Sessions, make_engine, make_sessions, transaction
from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from ..settings import get_settings

_NUL_REPLACEMENT = "\ufffd"


def _without_nul(value: Any) -> Any:
    if isinstance(value, str):
        return value.replace("\x00", _NUL_REPLACEMENT) if "\x00" in value else value
    if isinstance(value, dict):
        return {_without_nul(k): _without_nul(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_without_nul(v) for v in value]
    return value


def json_dumps(value: Any) -> str:
    return json.dumps(_without_nul(value))


@lru_cache
def get_engine() -> AsyncEngine:
    settings = get_settings()
    return make_engine(
        settings,
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout_s,
        json_serializer=json_dumps,
    )


@lru_cache
def get_sessionmaker() -> Sessions:
    return make_sessions(get_engine())


async def get_session() -> AsyncIterator[AsyncSession]:
    async with transaction(get_sessionmaker()) as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]


async def fetch_one[T](session: AsyncSession, model: type[T], *where: Any) -> T | None:
    stmt = select(model).where(*where)
    return (await session.execute(stmt)).scalar_one_or_none()
