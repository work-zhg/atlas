from __future__ import annotations

from abc import abstractmethod
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from itertools import islice, pairwise
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from atlas_base import known_timezone
from cronsim import CronSim, CronSimError
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from ..errors import AppError
from ..i18n import t

__all__ = [
    "AnyRule",
    "CalendarTime",
    "CronTime",
    "EveryInterval",
    "InvalidTaskTime",
    "Once",
    "TaskTime",
    "TimeRule",
    "Weekday",
]

type Clock = Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
type Weekday = Literal[1, 2, 3, 4, 5, 6, 7]
type Weekdays = Annotated[list[Weekday], Field(min_length=1, max_length=7)]
type Timezone = Annotated[str, AfterValidator(known_timezone)]

EVERY_DAY: tuple[Weekday, ...] = (1, 2, 3, 4, 5, 6, 7)

_CRON_FIELDS = 5
_SAMPLED = 200


class InvalidTaskTime(AppError):
    code = "INVALID_TASK_TIME"


def _minutes(clock: str) -> int:
    hour, minute = clock.split(":")
    return int(hour) * 60 + int(minute)


def _midnight(moment: datetime) -> datetime:
    return moment.replace(hour=0, minute=0, second=0, microsecond=0)


class TimeRule(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    @abstractmethod
    def next_after(self, local_moment: datetime) -> datetime | None: ...

    def problem(self) -> str | None:
        return None

    def tightest(self) -> timedelta | None:
        times = islice(self._from(datetime(2024, 1, 1)), _SAMPLED)
        return min((later - earlier for earlier, later in pairwise(times)), default=None)

    def _from(self, moment: datetime) -> Iterator[datetime]:
        while (following := self.next_after(moment)) is not None:
            yield following
            moment = following


class EveryInterval(TimeRule):
    """每隔几分钟一次，从时段开头数起。"""

    kind: Literal["interval"] = "interval"
    minutes: int = Field(ge=1, le=1440)
    start: Clock = "00:00"
    end: Clock = "23:59"
    weekdays: Weekdays = Field(default_factory=lambda: list(EVERY_DAY))

    def problem(self) -> str | None:
        return t("schedule.windowBackwards") if self.start > self.end else None

    def tightest(self) -> timedelta:
        return timedelta(minutes=self.minutes)

    def next_after(self, local_moment: datetime) -> datetime | None:
        opens, step = _minutes(self.start), self.minutes
        for ahead in range(8):
            day = _midnight(local_moment) + timedelta(days=ahead)
            if day.isoweekday() not in self.weekdays:
                continue
            since = local_moment - (day + timedelta(minutes=opens))
            passed = max(since // timedelta(minutes=step) + 1, 0)
            at = opens + passed * step
            if at <= _minutes(self.end):
                return day + timedelta(minutes=at)
        return None


class CalendarTime(TimeRule):
    """每天、每周、每月的几点几分。weekdays 和 day_of_month 只填一个。"""

    kind: Literal["calendar"] = "calendar"
    at: list[Clock] = Field(min_length=1, max_length=48)
    weekdays: Weekdays | None = None
    day_of_month: int | None = Field(default=None, ge=1, le=28)

    def problem(self) -> str | None:
        one = (self.weekdays is None) != (self.day_of_month is None)
        return None if one else t("schedule.weekdaysOrDay")

    def next_after(self, local_moment: datetime) -> datetime | None:
        clocks = sorted({_minutes(c) for c in self.at})
        for ahead in range(32):
            day = _midnight(local_moment) + timedelta(days=ahead)
            if not self._on(day):
                continue
            for clock in clocks:
                moment = day + timedelta(minutes=clock)
                if moment > local_moment:
                    return moment
        return None

    def _on(self, day: datetime) -> bool:
        if self.day_of_month is not None:
            return day.day == self.day_of_month
        return day.isoweekday() in (self.weekdays or ())


class Once(TimeRule):
    """某一天某一刻，只跑一次。at 是任务时区的当地时间。"""

    kind: Literal["once"] = "once"
    at: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}T([01]\d|2[0-3]):[0-5]\d$")]

    def problem(self) -> str | None:
        try:
            datetime.fromisoformat(self.at)
        except ValueError:
            return t("schedule.badDate")
        return None

    def tightest(self) -> None:
        return None

    def next_after(self, local_moment: datetime) -> datetime | None:
        at = datetime.fromisoformat(self.at)
        return at if at > local_moment else None


class CronTime(TimeRule):
    """五段的 Cron 表达式：分 时 日 月 星期。"""

    kind: Literal["cron"] = "cron"
    expression: str = Field(min_length=9, max_length=100)

    def problem(self) -> str | None:
        if len(self.expression.split()) != _CRON_FIELDS:
            return t("schedule.badCron")
        try:
            CronSim(self.expression, datetime(2024, 1, 1))
        except CronSimError:
            return t("schedule.badCron")
        return None

    def next_after(self, local_moment: datetime) -> datetime | None:
        return next(CronSim(self.expression, local_moment), None)


type AnyRule = Annotated[
    EveryInterval | CalendarTime | Once | CronTime, Field(discriminator="kind")
]


class TaskTime(BaseModel):
    model_config = ConfigDict(frozen=True)

    rule: AnyRule
    timezone: Timezone

    def next_after(self, moment: datetime) -> datetime | None:
        zone = ZoneInfo(self.timezone)
        local = moment.astimezone(zone).replace(tzinfo=None)
        while (following := self.rule.next_after(local)) is not None:
            for fold in (0, 1):
                at = following.replace(tzinfo=zone, fold=fold).astimezone(UTC)
                if at > moment:
                    return at
            local = following
        return None

    def upcoming(self, moment: datetime, count: int = 5) -> list[datetime]:
        times: list[datetime] = []
        while len(times) < count and (following := self.next_after(moment)) is not None:
            times.append(following)
            moment = following
        return times

    def check(self, min_interval: timedelta) -> None:
        wrong = self.rule.problem()
        if wrong is not None:
            raise InvalidTaskTime(wrong)
        tightest = self.rule.tightest()
        if tightest is not None and tightest < min_interval:
            minutes = int(min_interval.total_seconds()) // 60
            raise InvalidTaskTime(t("schedule.tooOften", count=minutes))
