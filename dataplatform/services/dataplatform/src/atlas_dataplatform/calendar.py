"""BizCalendar：「哪一天」的唯一算法。调度开哪天的批次、同步取哪一段、清理算到哪天，都问它。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

__all__ = ["BizCalendar"]

_DAY = timedelta(days=1)


@dataclass(frozen=True)
class BizCalendar:
    timezone: ZoneInfo
    #: 每天几点开前一天的批次
    open_at: time

    def _local(self, day: date, at: time) -> datetime:
        return datetime.combine(day, at, tzinfo=self.timezone).astimezone(UTC)

    def biz_date(self, moment: datetime) -> date:
        return moment.astimezone(self.timezone).date()

    def range(self, biz_date: date) -> tuple[datetime, datetime]:
        """这一天的起止时刻（左闭右开），世界标准时间。

        北京时间 12-22 = 12-21 16:00 到 12-22 16:00。
        """
        return self._local(biz_date, time.min), self._local(biz_date + _DAY, time.min)

    def due(self, now: datetime) -> date:
        """到现在为止该开的最近一天：过了 open_at 是昨天，没过是前天。"""
        local = now.astimezone(self.timezone)
        return local.date() - _DAY * (1 if local.time() >= self.open_at else 2)

    def deadline(self, biz_date: date, at: time) -> datetime:
        """这一天的数据最晚几点发布：第二天的几点。"""
        return self._local(biz_date + _DAY, at)
