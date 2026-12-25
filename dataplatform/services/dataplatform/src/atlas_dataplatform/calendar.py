from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

__all__ = ["BizCalendar"]

_DAY = timedelta(days=1)


@dataclass(frozen=True)
class BizCalendar:
    timezone: ZoneInfo
    open_at: time

    def _local(self, day: date, at: time) -> datetime:
        return datetime.combine(day, at, tzinfo=self.timezone).astimezone(UTC)

    def biz_date(self, moment: datetime) -> date:
        return moment.astimezone(self.timezone).date()

    def range(self, biz_date: date) -> tuple[datetime, datetime]:
        return self._local(biz_date, time.min), self._local(biz_date + _DAY, time.min)

    def due(self, now: datetime) -> date:
        local = now.astimezone(self.timezone)
        return local.date() - _DAY * (1 if local.time() >= self.open_at else 2)

    def deadline(self, biz_date: date, at: time) -> datetime:
        return self._local(biz_date + _DAY, at)
