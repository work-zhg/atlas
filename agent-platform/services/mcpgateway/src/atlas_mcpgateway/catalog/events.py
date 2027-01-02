from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from ..db.models import AnyService

__all__ = ["CatalogEvents"]


class CatalogEvents(Protocol):
    async def service_registered(self, service: AnyService, owners: Sequence[str]) -> None: ...

    async def service_renamed(self, service: AnyService) -> None: ...

    async def tools_deleted(self, service: AnyService, names: Sequence[str]) -> None: ...
