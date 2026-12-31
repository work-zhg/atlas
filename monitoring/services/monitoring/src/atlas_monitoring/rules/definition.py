from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID

from atlas_base import joined
from atlas_dataviews import Cell, spoken
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..i18n import t
from .evaluate import holds
from .syntax import ColumnKind, ExpressionError, Node, columns_of, parse
from .text import ValueName, figure, to_text

__all__ = [
    "CONDITIONS_MAX",
    "LEVEL_TITLES",
    "NAME_MAX",
    "Column",
    "Condition",
    "Engine",
    "Level",
    "Problem",
    "Remind",
    "RuleDef",
    "Window",
    "changes",
    "condition_text",
    "condition_texts",
    "facts_text",
    "main_column",
    "problems",
    "used_columns",
]

NAME_MAX = 60
CONDITIONS_MAX = 10


class Level(StrEnum):
    CRITICAL = "critical"
    WARNING = "warning"


LEVEL_TITLES = {Level.CRITICAL: t("level.critical"), Level.WARNING: t("level.warning")}


class Engine(StrEnum):
    SQL = "sql"
    PROMQL = "promql"


class Remind(StrEnum):
    DAILY = "daily"
    NEVER = "never"


class Window(StrEnum):
    DAYTIME = "daytime"
    ANYTIME = "anytime"


type Name = Annotated[str, StringConstraints(strip_whitespace=True, max_length=NAME_MAX)]
type Unit = Annotated[str, StringConstraints(strip_whitespace=True, max_length=12)]
type Hold = Annotated[int, Field(ge=0, le=1440)]


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Column(_Part):
    """查询结果的一列。title、unit 是在规则里改的，null 就用 titles、units（视图里写的）。"""

    name: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    kind: ColumnKind = ColumnKind.NUMBER
    title: Name | None = None
    unit: Unit | None = None
    titles: Annotated[dict[str, str], Field(max_length=5)] = {}
    units: Annotated[dict[str, str], Field(max_length=5)] = {}

    @property
    def shown(self) -> ValueName:
        unit = spoken(self.units) if self.unit is None else self.unit
        return ValueName(self.title or spoken(self.titles) or self.name, unit)


class Condition(_Part):
    """一个触发条件：用结果里的列写一个判断，选一个级别，写明通知谁。"""

    when: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    level: Level = Level.WARNING
    channels: Annotated[list[UUID], Field(max_length=20)] = []
    hold_minutes: Hold = 0


class RuleDef(_Part):
    """一条规则的全部内容：查什么、多少算超、通知谁。"""

    name: Name = ""
    query: Annotated[str, StringConstraints(max_length=20_000)] = ""
    columns: Annotated[list[Column], Field(max_length=50)] = []
    conditions: Annotated[list[Condition], Field(min_length=1, max_length=CONDITIONS_MAX)]
    remind: Remind = Remind.DAILY
    window: Window = Window.DAYTIME
    tell_recovery: bool = True

    @property
    def kinds(self) -> dict[str, ColumnKind]:
        return {c.name: c.kind for c in self.columns}

    @property
    def channels(self) -> set[UUID]:
        return {c for condition in self.conditions for c in condition.channels}

    @property
    def digest(self) -> str:
        body = self.model_dump(mode="json", exclude={"columns"})
        body["columns"] = sorted(
            [c.name, c.title, c.unit]
            for c in self.columns
            if c.title is not None or c.unit is not None
        )
        for condition in body["conditions"]:
            condition["channels"].sort()
        text = json.dumps(body, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()[:16]

    def hits(self, row: Mapping[str, Cell]) -> list[int]:
        found = []
        for i, condition in enumerate(self.conditions):
            node = _tree(condition.when)
            if node is not None and holds(node, row):
                found.append(i)
        return found

    def top(self, hits: Sequence[int]) -> int:
        known = [i for i in hits if i < len(self.conditions)] or [0]
        critical = [i for i in known if self.conditions[i].level is Level.CRITICAL]
        return (critical or known)[0]

    def targets(self, hits: Sequence[int]) -> list[UUID]:
        return [
            *dict.fromkeys(
                c for i in hits if i < len(self.conditions) for c in self.conditions[i].channels
            )
        ]


@dataclass(frozen=True)
class Problem:
    field: str
    message: str


@lru_cache(maxsize=4096)
def _tree(when: str) -> Node | None:
    try:
        return parse(when)
    except ExpressionError:
        return None


def condition_text(d: RuleDef, condition: Condition) -> str:
    node = _tree(condition.when)
    if node is None:
        return condition.when
    said = to_text(node, {c.name: c.shown for c in d.columns})
    if not condition.hold_minutes:
        return said
    return t("condition.held", condition=said, count=condition.hold_minutes)


def condition_texts(d: RuleDef) -> list[tuple[Level, str]]:
    return [(c.level, condition_text(d, c)) for c in d.conditions]


def used_columns(d: RuleDef) -> list[Column]:
    trees = [node for c in d.conditions if (node := _tree(c.when)) is not None]
    used = {name for node in trees for name in columns_of(node)}
    numbers = [c for c in d.columns if c.kind is ColumnKind.NUMBER]
    return [c for c in numbers if c.name in used] or numbers[:1]


def main_column(d: RuleDef) -> str | None:
    return next((c.name for c in used_columns(d)), None)


def facts_text(d: RuleDef, row: Mapping[str, Cell]) -> str:
    said = [
        (c.shown.name, figure(value, c.shown.unit))
        for c in used_columns(d)
        if isinstance(value := row.get(c.name), int | float)
    ]
    if len(said) == 1:
        return said[0][1]
    return joined(t("rule.fact", name=name, value=value) for name, value in said)


def problems(d: RuleDef, engine: Engine, channels: Collection[UUID]) -> list[Problem]:
    return [*_basics(d, engine), *_conditions(d, set(channels))]


def _basics(d: RuleDef, engine: Engine) -> Iterator[Problem]:
    if not d.name:
        yield Problem("name", t("rule.enterName"))
    if not d.query.strip():
        yield Problem(
            "query", t("rule.enterSql") if engine is Engine.SQL else t("rule.enterPromql")
        )


def _conditions(d: RuleDef, channels: set[UUID]) -> Iterator[Problem]:
    for i, condition in enumerate(d.conditions):
        try:
            parse(condition.when, d.kinds)
        except ExpressionError as exc:
            yield Problem(f"conditions.{i}.when", exc.args[0])
        if not channels & set(condition.channels):
            yield Problem(f"conditions.{i}.channels", t("rule.chooseChannels"))


def changes(old: RuleDef | None, new: RuleDef) -> str:
    if old is None:
        return t("change.created")
    return joined(_changes(old, new)) or t("change.none")


def _changes(old: RuleDef, new: RuleDef) -> Iterator[str]:
    if old.name != new.name:
        yield t("change.renamed", before=old.name, after=new.name)
    if old.query != new.query:
        yield t("change.query")
    if [c.shown for c in old.columns] != [c.shown for c in new.columns] and old.query == new.query:
        yield t("change.columns")
    yield from _condition_changes(old, new)
    settings: tuple[Literal["remind", "window", "tell_recovery"], ...]
    settings = ("remind", "window", "tell_recovery")
    if any(getattr(old, name) != getattr(new, name) for name in settings):
        yield t("change.notice")


def _condition_changes(old: RuleDef, new: RuleDef) -> Iterator[str]:
    before, after = list(old.conditions), list(new.conditions)
    for condition in [c for c in after if c in before]:
        before.remove(condition)
        after.remove(condition)
    for i, now in enumerate(after):
        said, title = condition_text(new, now), LEVEL_TITLES[now.level]
        was = before[i] if i < len(before) else None
        if was is None:
            yield t("change.conditionAdded", level=title, condition=said)
        elif (was.when, was.level, was.hold_minutes) != (now.when, now.level, now.hold_minutes):
            yield t("change.conditionEdited", level=title, condition=said)
        else:
            yield t("change.conditionChannels", level=title)
    for was in before[len(after) :]:
        title = LEVEL_TITLES[was.level]
        yield t("change.conditionRemoved", level=title, condition=condition_text(old, was))
