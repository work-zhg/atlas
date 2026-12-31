from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from atlas_ucclient import Level

from .grants import ViewGrants
from .model import Asker, DataView

__all__ = ["GrantedPermit", "PersonPermit", "ViewPermit"]


class ViewPermit(Protocol):
    async def missing(self, views: Sequence[DataView], asker: Asker) -> list[DataView]: ...


class GrantedPermit:
    async def missing(self, views: Sequence[DataView], asker: Asker) -> list[DataView]:
        return [v for v in views if not asker.sees(v)]


class PersonPermit:
    def __init__(self, grants: ViewGrants) -> None:
        self._grants = grants

    async def missing(self, views: Sequence[DataView], asker: Asker) -> list[DataView]:
        levels = await self._grants.levels(asker, [v.name for v in views])
        return [
            v for v in views if not asker.sees(v) or levels.get(v.name, Level.NONE) < Level.READ
        ]
