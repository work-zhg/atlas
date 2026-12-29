from __future__ import annotations

from datetime import date, datetime

from ..alerts import AlertKind, Alerts
from ..calendar import BizCalendar
from ..catalog import CatalogService
from ..catalog.names import title_of, topic_title
from ..db.session import Sessions
from ..i18n import t
from ..release import ReleaseService
from .repository import BatchRepository
from .service import ScheduleService

__all__ = ["DeadlineWatch"]


class DeadlineWatch:
    def __init__(
        self,
        sessions: Sessions,
        catalog: CatalogService,
        schedule: ScheduleService,
        releases: ReleaseService,
        alerts: Alerts,
        calendar: BizCalendar,
    ) -> None:
        self._sessions = sessions
        self._catalog = catalog
        self._schedule = schedule
        self._releases = releases
        self._alerts = alerts
        self._calendar = calendar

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
            missing = await self._releases.unreleased(mine, biz_date, biz_date)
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
