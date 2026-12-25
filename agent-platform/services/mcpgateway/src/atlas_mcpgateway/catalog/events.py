from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from ..db.models import AnyService

__all__ = ["CatalogEvents"]


class CatalogEvents(Protocol):
    async def service_registered(self, service: AnyService, owner: str) -> None: ...

    async def service_renamed(self, service: AnyService) -> None: ...

    async def tools_removed(self, service: AnyService, names: Sequence[str]) -> None: ...
