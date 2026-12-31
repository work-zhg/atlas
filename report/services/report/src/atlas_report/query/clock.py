from __future__ import annotations

from collections.abc import Callable, Collection, Iterable
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from atlas_dataviews import DataClock, Every, Fresh, ViewCatalog, ViewsUnreadable

from ..datasets import DatasetDef

__all__ = ["Moments"]


class Moments:
    def __init__(
        self,
        catalog: ViewCatalog,
        clock: DataClock,
        *,
        now: Callable[[], datetime],
        timezone: Callable[[], str],
    ) -> None:
        self._catalog = catalog
        self._clock = clock
        self._now = now
        self._timezone = timezone

    @property
    def real(self) -> datetime:
        return self._now()

    def aware(self, until: datetime) -> datetime:
        return self._clock.aware(until)

    async def of(self, defs: Iterable[DatasetDef]) -> dict[UUID, datetime]:
        wanted = {d.dataset_uuid: d.views for d in defs}
        fresh = await self._fresh({n for views in wanted.values() for n in views})
        real, zone = self.real, ZoneInfo(self._timezone())
        out = {}
        for uuid, views in wanted.items():
            untils = [fresh[n].until for n in views if n in fresh]
            out[uuid] = min(untils).astimezone(zone) if untils else real
        return out

    async def late(self, views: Collection[str]) -> bool:
        return any(f.late for f in (await self._fresh(views)).values())

    async def by_minutes(self, views: Collection[str]) -> bool:
        if not views:
            return False
        try:
            known = await self._catalog.views()
        except ViewsUnreadable:
            return True
        return any(known[n].every is Every.MINUTES for n in views if n in known)

    async def _fresh(self, names: Collection[str]) -> dict[str, Fresh]:
        if not names:
            return {}
        try:
            known = await self._catalog.views()
        except ViewsUnreadable:
            return {}
        return await self._clock.of({n: known[n] for n in names if n in known})
