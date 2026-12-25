from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Protocol

from atlas_base import utcnow
from atlas_servicekit import affected
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from ..db.models import EnhanceCacheEntry

if TYPE_CHECKING:
    from collections.abc import Iterable

    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

__all__ = ["RETENTION", "DbEnhanceCache", "EnhanceCache", "cleanup"]

RETENTION = timedelta(days=30)


class EnhanceCache(Protocol):
    async def get_many(self, keys: Iterable[str]) -> dict[str, str]: ...

    async def put(self, key: str, value: str) -> None: ...


class DbEnhanceCache:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get_many(self, keys: Iterable[str]) -> dict[str, str]:
        wanted = list(dict.fromkeys(keys))
        if not wanted:
            return {}
        cutoff = utcnow() - RETENTION
        async with self._sessions() as s:
            rows = await s.execute(
                select(EnhanceCacheEntry.cache_key, EnhanceCacheEntry.value).where(
                    EnhanceCacheEntry.cache_key.in_(wanted),
                    EnhanceCacheEntry.created_at >= cutoff,
                )
            )
            return {k: v for k, v in rows}

    async def put(self, key: str, value: str) -> None:
        async with self._sessions() as s:
            s.add(EnhanceCacheEntry(cache_key=key, value=value))
            try:
                await s.commit()
            except IntegrityError:
                await s.rollback()


async def cleanup(sessions: async_sessionmaker[AsyncSession]) -> int:
    cutoff = utcnow() - RETENTION
    with TenantScope.system(SystemReason.SWEEP):
        async with sessions() as s:
            result = await s.execute(
                delete(EnhanceCacheEntry).where(EnhanceCacheEntry.created_at < cutoff)
            )
            await s.commit()
    return affected(result)
