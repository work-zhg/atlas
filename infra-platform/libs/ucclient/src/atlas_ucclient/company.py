from __future__ import annotations

from uuid import UUID

from .client import UserCenterClient

__all__ = ["PlatformCompany"]


class PlatformCompany:
    def __init__(self, uc: UserCenterClient) -> None:
        self._uc = uc
        self._known: UUID | None = None

    @property
    def known(self) -> UUID | None:
        return self._known

    async def find(self) -> UUID | None:
        if self._known is None:
            own = next((c for c in await self._uc.tenants() if c["is_system"]), None)
            self._known = UUID(own["id"]) if own else None
        return self._known
