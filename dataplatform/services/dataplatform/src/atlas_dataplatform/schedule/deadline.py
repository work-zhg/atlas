from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from atlas_dataviews import Every

from ..alerts import AlertKind, Alerts
from ..calendar import BizCalendar
from ..catalog import CatalogService, TableInfo
from ..catalog.names import title_of, topic_title
from ..db.session import Sessions
from ..i18n import t
from ..release import FreshnessBoard, Released, ReleaseService
from .model import Batch, BatchKind
from .repository import BatchRepository
from .service import ScheduleService

__all__ = ["DeadlineWatch", "LiveStanding"]

BEHIND_AFTER = timedelta(minutes=10)


@dataclass(frozen=True)
class LiveStanding:
    data_until: datetime | None
    behind: timedelta | None


class DeadlineWatch:
    def __init__(
        self,
        sessions: Sessions,
        catalog: CatalogService,
        schedule: ScheduleService,
        releases: ReleaseService,
        freshness: FreshnessBoard,
        alerts: Alerts,
        calendar: BizCalendar,
        live_every_s: Callable[[], int],
    ) -> None:
        self._sessions = sessions
        self._catalog = catalog
        self._schedule = schedule
        self._releases = releases
        self._freshness = freshness
        self._alerts = alerts
        self._calendar = calendar
        self._live_every_s = live_every_s

    async def of(self, biz_date: date) -> dict[str, datetime]:
        async with self._sessions() as s:
            first = await BatchRepository(s).first_daily()
        if first is None:
            return {}
        return {
            t.code: at
            for t in await self._catalog.topic_rows()
            if (at := self._calendar.deadline(biz_date, t.deadline)) > first.created_at
        }

    async def overdue(self, now: datetime) -> list[str]:
        biz_date = self._calendar.due(now)
        deadlines = await self.of(biz_date)
        tables = await self._schedule.topic_tables()
        late = []
        # 逐个：主题只有几个
        for topic in await self._catalog.topic_rows():
            mine = tables.get(topic.code)
            if not mine or topic.code not in deadlines or now < deadlines[topic.code]:
                continue
            missing = await self._releases.unreleased(mine, biz_date, biz_date, settled=True)
            if not missing:
                continue
            late.append(topic.code)
            await self._alerts.add(
                AlertKind.LATE,
                t(
                    "alert.late",
                    topic=topic_title(topic.code, topic.title),
                    biz_date=biz_date,
                    deadline=f"{topic.deadline:%H:%M}",
                    missing=[title_of(table) for table, _ in missing],
                ),
                dedupe_key=f"{topic.code}:{biz_date}",
                biz_date=biz_date,
            )
        return late

    async def live(
        self, now: datetime, tables: Mapping[str, Sequence[TableInfo]]
    ) -> dict[str, LiveStanding]:
        async with self._sessions() as s:
            repo = BatchRepository(s)
            first = await repo.first_live()
            daily = await repo.running(BatchKind.DAILY)
        out = {}
        # 逐个：主题只有几个
        for topic, all_tables in tables.items():
            minutes = [t for t in all_tables if t.every is Every.MINUTES]
            if minutes:
                released = await self._freshness.latest(minutes, settled=False)
                since = None if daily else self._since(first, released)
                late = now - since if since is not None else timedelta()
                limit = max(BEHIND_AFTER, 2 * timedelta(seconds=self._live_every_s()))
                out[topic] = LiveStanding(released.data_until, late if late > limit else None)
        return out

    def _since(self, first: Batch | None, released: Released) -> datetime | None:
        if first is None or not self._live_every_s():
            return None
        return max(first.created_at, released.data_until or first.created_at)

    async def behind(self, now: datetime) -> list[str]:
        standing = await self.live(now, await self._schedule.topic_tables())
        stopped = {topic: s for topic, s in standing.items() if s.behind is not None}
        titles = {t.code: topic_title(t.code, t.title) for t in await self._catalog.topic_rows()}
        # 逐个：主题只有几个，平时一个都没有
        for topic, one in stopped.items():
            assert one.behind is not None
            since = now - one.behind
            await self._alerts.add(
                AlertKind.BEHIND,
                t(
                    "alert.behind",
                    topic=titles[topic],
                    until=f"{since.astimezone(self._calendar.timezone):%m-%d %H:%M}",
                    count=int(one.behind.total_seconds() // 60),
                ),
                dedupe_key=f"{topic}:{since:%Y-%m-%dT%H}",
                biz_date=self._calendar.biz_date(since),
            )
        return [*stopped]
