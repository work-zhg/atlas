from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from .cache import BatchCache
from .client import UserCenterClient
from .models import AuthzSnapshot

__all__ = ["Snapshots"]


class Snapshots:
    def __init__(self, ttl_s: float | Callable[[], float]) -> None:
        self._ttl = ttl_s if callable(ttl_s) else lambda: ttl_s
        self._cache: BatchCache[tuple[str, UUID], AuthzSnapshot] = BatchCache()

    async def of(self, client: UserCenterClient, uid: str, tenant: UUID) -> AuthzSnapshot:
        return await self._cache.get(
            (uid, tenant),
            self._ttl(),
            lambda: client.authz(uid, tenant),
            keep=lambda snap: snap.can_access and not snap.disabled,
        )

    def forget(self, uid: str, tenant: UUID) -> None:
        self._cache.forget((uid, tenant))

    def clear(self) -> None:
        self._cache.clear()
