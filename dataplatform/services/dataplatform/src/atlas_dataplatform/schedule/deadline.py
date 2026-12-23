"""DeadlineWatch：到了主题的最晚完成时间还没发布，记一条告警通知平台数据运维。"""

from __future__ import annotations

from datetime import date, datetime

from ..alerts import AlertKind, Alerts
from ..calendar import BizCalendar
from ..catalog import CatalogService
from ..db.session import Sessions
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
        """每个主题这一天最晚几点要发布。刚装好、第一批过了点才开的，不催。"""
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
        """到了最晚完成时间还没发布的主题；每个主题每天只告警一次。"""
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
                f"「{topic.title}」{biz_date} 的数据过了 {topic.deadline:%H:%M} 还没发布，"
                f"还差：{', '.join(t.title for t, _ in missing)}",
                dedupe_key=f"{topic.code}:{biz_date}",
                biz_date=biz_date,
            )
        return late
