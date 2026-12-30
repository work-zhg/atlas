from __future__ import annotations

import math
from collections import Counter
from collections.abc import Collection, Iterator
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from atlas_base import joined
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from ..configs import LEVEL_TITLES, Level, Problem
from ..i18n import t
from .catalog import Catalog, Metric, spoken
from .figures import figure

__all__ = [
    "Op",
    "Picked",
    "Remind",
    "RuleDef",
    "Span",
    "Threshold",
    "Window",
    "changed",
    "condition_text",
    "problems",
]

LEVELS_MAX = 2


def _finite(value: float | None) -> float | None:
    if value is not None and not math.isfinite(value):
        raise ValueError("只能是有限的数")
    return value


Name = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]
Shown = Annotated[str, StringConstraints(max_length=200)]


class Span(StrEnum):
    """盯多长时间的数：昨天一天，或本月累计。都按数据的日期算。"""

    DAY = "day"
    MONTH = "month"


class Op(StrEnum):
    ABOVE = "above"
    BELOW = "below"


class Remind(StrEnum):
    DAILY = "daily"
    NEVER = "never"


class Window(StrEnum):
    DAYTIME = "daytime"
    ANYTIME = "anytime"


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Picked(_Part):
    key: Shown
    name: Shown = ""


class Threshold(_Part):
    level: Level = Level.WARNING
    op: Op = Op.ABOVE
    value: Annotated[float | None, AfterValidator(_finite)] = None
    channels: Annotated[list[UUID], Field(max_length=20)] = []

    def reached(self, value: float | None) -> bool:
        if value is None or self.value is None:
            return False
        return value > self.value if self.op is Op.ABOVE else value < self.value


class RuleDef(_Part):
    """一条业务告警规则：盯哪个数、按什么分开看、多少算超、通知谁。"""

    name: Name = ""
    metric: Annotated[str, StringConstraints(max_length=40)]
    span: Span = Span.MONTH
    group: Annotated[str, StringConstraints(max_length=40)] = ""
    within: Annotated[str, StringConstraints(max_length=40)] = ""
    only: Annotated[list[Picked], Field(max_length=200)] = []
    levels: Annotated[list[Threshold], Field(min_length=1, max_length=LEVELS_MAX)]
    remind: Remind = Remind.DAILY
    window: Window = Window.DAYTIME
    tell_recovery: bool = True

    @property
    def subject(self) -> tuple[str, Span, str, str, frozenset[str]]:
        return self.metric, self.span, self.group, self.within, frozenset(p.key for p in self.only)

    @property
    def channels(self) -> set[UUID]:
        return {c for level in self.levels for c in level.channels}

    def judge(self, value: float | None) -> Threshold | None:
        hits = [level for level in self.levels if level.reached(value)]
        return next((h for h in hits if h.level is Level.CRITICAL), hits[0] if hits else None)


def condition_text(level: Threshold, metric: Metric) -> str:
    number = figure(level.value or 0, spoken(metric.unit))
    if level.op is Op.ABOVE:
        return t("business.above", number=number)
    return t("business.below", number=number)


def problems(d: RuleDef, catalog: Catalog, channels: Collection[UUID]) -> list[Problem]:
    return [*_basics(d, catalog), *_levels(d, channels)]


def _basics(d: RuleDef, catalog: Catalog) -> Iterator[Problem]:
    if not d.name:
        yield Problem("name", t("rule.enterName"))
    where = catalog.find(d.metric)
    if where is None:
        yield Problem("metric", t("business.metricGone"))
        return
    if d.group and where.table.dimension(d.group) is None:
        yield Problem("group", t("business.dimensionGone"))
    if d.within:
        within = where.table.dimension(d.within)
        if within is None:
            yield Problem("within", t("business.dimensionGone"))
        elif not d.only:
            yield Problem("only", t("business.choose", what=spoken(within.title)))
        if any(n > 1 for n in Counter(p.key for p in d.only).values()):
            yield Problem("only", t("business.chosenTwice"))


def _levels(d: RuleDef, channels: Collection[UUID]) -> Iterator[Problem]:
    if len({level.level for level in d.levels}) != len(d.levels):
        yield Problem("levels", t("business.sameLevel"))
    for i, level in enumerate(d.levels):
        if level.value is None:
            yield Problem(f"levels.{i}.value", t("business.enterNumber"))
        if not set(level.channels) & set(channels):
            yield Problem(f"levels.{i}.channels", t("business.chooseChannel"))


def changed(old: RuleDef | None, new: RuleDef, catalog: Catalog) -> str:
    if old is None:
        return t("change.created")
    return joined(_changes(old, new, catalog)) or t("change.none")


def _changes(old: RuleDef, new: RuleDef, catalog: Catalog) -> Iterator[str]:
    if old.name != new.name:
        yield t("change.renamed", before=old.name, after=new.name)
    if old.subject != new.subject:
        yield t("business.changedSubject")
    where = catalog.find(new.metric)
    before = {level.level: level for level in old.levels}
    for level in new.levels:
        was = before.pop(level.level, None)
        title = LEVEL_TITLES[level.level]
        condition = condition_text(level, where.metric) if where else ""
        if was is None:
            yield t("business.levelAdded", level=title, condition=condition)
            continue
        if (was.op, was.value) != (level.op, level.value):
            yield t("business.levelEdited", level=title, condition=condition)
        if set(was.channels) != set(level.channels):
            yield t("business.levelChannels", level=title)
    for level in before.values():
        yield t("business.levelRemoved", level=LEVEL_TITLES[level.level])
    if (old.remind, old.window, old.tell_recovery) != (new.remind, new.window, new.tell_recovery):
        yield t("business.changedNotice")
