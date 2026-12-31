from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from .catalog import ViewCatalog
from .errors import ViewsUnreadable
from .model import DataView, Every

__all__ = ["DataClock", "Fresh"]

MINUTES_LATE = timedelta(minutes=30)
DAILY_BY = time(9, 0)


@dataclass(frozen=True)
class Fresh:
    until: datetime
    late: bool


class DataClock:
    def __init__(
        self, catalog: ViewCatalog, *, timezone: Callable[[], str], now: Callable[[], datetime]
    ) -> None:
        self._catalog = catalog
        self._timezone = timezone
        self._now = now

    def aware(self, until: datetime) -> datetime:
        return until if until.tzinfo else until.replace(tzinfo=ZoneInfo(self._timezone()))

    async def of(self, views: Mapping[str, DataView]) -> dict[str, Fresh]:
        try:
            found = await self._catalog.freshness()
        except ViewsUnreadable:
            return {}
        untils = {n: self.aware(found[n].until) for n in views if n in found}
        return {n: Fresh(at, self._late(views[n], at)) for n, at in untils.items()}

    async def oldest_late(self, names: Collection[str]) -> datetime | None:
        try:
            views = await self._catalog.views()
        except ViewsUnreadable:
            return None
        fresh = await self.of({n: views[n] for n in names if n in views})
        return min((f.until for f in fresh.values() if f.late), default=None)

    def _late(self, view: DataView, until: datetime) -> bool:
        now = self._now()
        if view.every is Every.MINUTES:
            return now - until > MINUTES_LATE
        local = now.astimezone(ZoneInfo(self._timezone()))
        today = local.replace(hour=0, minute=0, second=0, microsecond=0)
        expected = today if local.time() >= DAILY_BY else today - timedelta(days=1)
        return until < expected
