from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from atlas_notices import CatchUpReason, Notices, Signal
from atlas_tenancy import TenantScope
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..caching import MISS, ExpiringCache
from ..db.models import ServiceModel
from ..db.session import fetch_one, get_sessionmaker
from ..notices import SERVICE_MODEL_CHANGED

__all__ = [
    "ServiceModelRepository",
    "cached_binding",
    "follow_changes",
    "reset_service_model_cache",
]

_cache: ExpiringCache[tuple[UUID, str], ServiceModel | None] = ExpiringCache(10_000)


def reset_service_model_cache() -> None:
    _cache.clear()


def follow_changes(notices: Notices) -> None:
    async def changed(signal: Signal) -> None:
        for purpose in signal.ids:
            _cache.pop((TenantScope.require(), purpose))

    async def missed(_: CatchUpReason) -> None:
        _cache.clear()

    notices.on(SERVICE_MODEL_CHANGED, changed, catch_up=missed)


async def cached_binding(purpose: str) -> ServiceModel | None:
    slot = (TenantScope.require(), purpose)
    if (hit := _cache.get(slot)) is not MISS:
        return hit
    async with get_sessionmaker()() as session:
        found = await ServiceModelRepository(session).get(purpose)
    _cache.put(slot, found, SERVICE_MODEL_CHANGED.fallback_s)
    return found


class ServiceModelRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, purpose: str) -> ServiceModel | None:
        return await fetch_one(self._session, ServiceModel, ServiceModel.purpose == purpose)

    async def list(self) -> dict[str, ServiceModel]:
        return {r.purpose: r for r in await self._session.scalars(select(ServiceModel))}

    async def save(self, bindings: Collection[ServiceModel]) -> None:
        existing = await self.list()
        for row in bindings:
            if (found := existing.get(row.purpose)) is None:
                self._session.add(row)
            else:
                found.client_type, found.client_code = row.client_type, row.client_code
                found.model, found.updated_by_uuid = row.model, row.updated_by_uuid
        await self._session.flush()

    async def delete(self, purpose: str) -> bool:
        row = await self.get(purpose)
        if row is None:
            return False
        await self._session.delete(row)
        await self._session.flush()
        return True
