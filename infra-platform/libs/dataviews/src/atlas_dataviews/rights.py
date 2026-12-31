from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping

from atlas_ucclient import Level

from .catalog import ViewCatalog
from .errors import ViewsUnreadable
from .grants import ViewGrants
from .model import Asker, DataView, ViewKind, spoken

__all__ = ["ViewRights"]


class ViewRights:
    def __init__(self, catalog: ViewCatalog, grants: ViewGrants) -> None:
        self._catalog = catalog
        self._grants = grants
        self._platform: frozenset[str] = frozenset()

    async def levels(self, asker: Asker, names: Collection[str]) -> dict[str, Level]:
        if not names:
            return {}
        platform = frozenset() if asker.platform else await self.platform_views()
        return await self._grants.levels(asker, [n for n in names if n not in platform])

    async def readable(self, asker: Asker, names: Collection[str]) -> set[str]:
        return {n for n, level in (await self.levels(asker, names)).items() if level >= Level.READ}

    async def owners(self, asker: Asker, views: Iterable[DataView]) -> dict[str, list[str]]:
        return await self._grants.owners(asker, [*views])

    async def owners_of(self, asker: Asker, names: Collection[str]) -> dict[str, list[str]]:
        views = await self._catalog.views()
        return await self.owners(asker, [views[n] for n in names if n in views])

    async def titles(self) -> Mapping[str, str]:
        try:
            return {n: spoken(v.title) for n, v in (await self._catalog.views()).items()}
        except ViewsUnreadable:
            return {}

    async def platform_views(self) -> frozenset[str]:
        try:
            views = await self._catalog.views()
        except ViewsUnreadable:
            return self._platform
        self._platform = frozenset(n for n, v in views.items() if v.kind is ViewKind.PLATFORM)
        return self._platform
