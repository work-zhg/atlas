from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, tzinfo
from uuid import UUID

from ..calendar import BizCalendar
from ..catalog import TableInfo
from ..db.session import Sessions
from ..warehouse import FRESHNESS_TABLE, Warehouse
from .model import Release
from .repository import ReleaseRepository

__all__ = ["FreshnessBoard", "Released"]


@dataclass(frozen=True)
class Released:
    biz_date: date | None = None
    released_at: datetime | None = None
    data_until: datetime | None = None
    settled: bool = True


class FreshnessBoard:
    def __init__(self, sessions: Sessions, warehouse: Warehouse, calendar: BizCalendar) -> None:
        self._sessions = sessions
        self._warehouse = warehouse
        self._calendar = calendar
        self._shown: dict[str, Released] = {}

    async def refresh(self, tables: Sequence[TableInfo]) -> date | None:
        whole, releases = await self._look(tables, settled=False)
        if whole.biz_date is None:
            return None
        shown = [t for t in tables if t.published]
        now = {
            t.code: replace(whole, released_at=releases[t.table_uuid].released_at) for t in shown
        }
        if all(self._shown.get(code) == value for code, value in now.items()):
            return whole.biz_date
        await self._warehouse.ensure_freshness()
        await self._warehouse.upsert(
            FRESHNESS_TABLE,
            ("table_name", "table_title", "biz_date", "released_at", "data_until", "settled"),
            [
                (
                    t.code,
                    t.title,
                    whole.biz_date.isoformat(),
                    _written(now[t.code].released_at),
                    _written(whole.data_until, self._calendar.timezone),
                    int(whole.settled),
                )
                for t in shown
            ],
        )
        self._shown |= now
        return whole.biz_date

    async def latest(self, tables: Sequence[TableInfo], *, settled: bool) -> Released:
        return (await self._look(tables, settled=settled))[0]

    async def _look(
        self, tables: Sequence[TableInfo], *, settled: bool
    ) -> tuple[Released, dict[UUID, Release]]:
        ids = [t.table_uuid for t in tables]
        async with self._sessions() as s:
            repo = ReleaseRepository(s)
            latest = await repo.latest_complete(ids, settled=settled)
            if latest is None:
                return Released(), {}
            releases = await repo.on(ids, latest)
        whole_day = self._calendar.range(latest)[1]
        whole = Released(
            latest,
            max(r.released_at for r in releases.values()),
            min(r.data_until or whole_day for r in releases.values()),
            all(r.settled for r in releases.values()),
        )
        return whole, releases


def _written(at: datetime | None, zone: tzinfo = UTC) -> str | None:
    return f"{at.astimezone(zone):%Y-%m-%d %H:%M:%S}" if at else None
