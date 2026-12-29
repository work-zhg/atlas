from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from atlas_base import joined
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..i18n import t
from ..metrics import Source
from ..rules import ExpressionError, parse

__all__ = [
    "Definition",
    "Dimension",
    "Hours",
    "Level",
    "Problem",
    "Repeat",
    "Route",
    "Rule",
    "Value",
    "changes",
    "problems",
    "routes_for",
]

RESERVED = frozenset({"alertname", "config", "origin", "rule"})

Name = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]
Column = Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)]


class Level(StrEnum):
    CRITICAL = "critical"
    WARNING = "warning"


class Repeat(StrEnum):
    HOURLY = "hourly"
    DAILY = "daily"
    ONCE = "once"


class Hours(StrEnum):
    ANY = "any"
    DAY = "day"


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Dimension(_Part):
    column: Column
    name: Name = ""

    @property
    def title(self) -> str:
        return self.name or self.column


class Value(_Part):
    column: Column
    name: Name = ""
    unit: Annotated[str, StringConstraints(strip_whitespace=True, max_length=12)] = ""

    @property
    def title(self) -> str:
        return self.name or self.column


class Rule(_Part):
    id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
    name: Name = ""
    expression: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    hold_minutes: Annotated[int, Field(ge=0, le=1440)] = 0


class Route(_Part):
    """哪些告警 → 发给谁。rules 空 = 全部规则；dimension 空 = 不看维度的取值。"""

    rules: Annotated[list[str], Field(max_length=20)] = []
    dimension: Column = ""
    equals: Annotated[str, StringConstraints(max_length=200)] = ""
    channel_uuid: UUID | None = None
    level: Level = Level.WARNING
    repeat: Repeat = Repeat.DAILY
    hours: Hours = Hours.DAY

    def covers(self, rule_id: str, labels: Mapping[str, str]) -> bool:
        if self.rules and rule_id not in self.rules:
            return False
        return not self.dimension or labels.get(self.dimension) == self.equals

    @property
    def key(self) -> str:
        return f"{self.channel_uuid}:{self.level.value}"


FALLBACK = Route()


class Definition(_Part):
    name: Name
    source: Source = Source.PROMQL
    query: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20_000)] = ""
    every_minutes: Literal[1, 5, 15, 60] = 5
    dimensions: Annotated[list[Dimension], Field(max_length=10)] = []
    values: Annotated[list[Value], Field(max_length=10)] = []
    rules: Annotated[list[Rule], Field(max_length=20)] = []
    routes: Annotated[list[Route], Field(max_length=20)] = []

    def rule(self, rule_id: str) -> Rule | None:
        return next((r for r in self.rules if r.id == rule_id), None)


@dataclass(frozen=True)
class Problem:
    field: str
    message: str


def routes_for(definition: Definition, rule_id: str, labels: Mapping[str, str]) -> list[Route]:
    found = {r.key: r for r in reversed(definition.routes) if r.covers(rule_id, labels)}
    return [*reversed(found.values())] or [FALLBACK]


def problems(definition: Definition, channels: Collection[UUID]) -> list[Problem]:
    return [
        *_basics(definition),
        *_columns(definition),
        *_rules(definition),
        *_routes(definition, channels),
    ]


def _basics(d: Definition) -> Iterator[Problem]:
    if not d.name:
        yield Problem("name", t("rule.enterName"))
    if not d.query:
        yield Problem(
            "query", t("rule.enterSql") if d.source is Source.SQL else t("rule.enterPromql")
        )


def _columns(d: Definition) -> Iterator[Problem]:
    if not d.values:
        yield Problem("values", t("rule.addValue"))
    if d.source is Source.PROMQL and len(d.values) > 1:
        yield Problem("values", t("rule.promqlOneValue"))
    kinds = {"dimensions": [x.column for x in d.dimensions], "values": [v.column for v in d.values]}
    seen = Counter(name for columns in kinds.values() for name in columns)
    for kind, columns in kinds.items():
        for i, name in enumerate(columns):
            field = f"{kind}.{i}"
            if not name.isascii() or not name.isidentifier():
                yield Problem(field, t("rule.badColumn"))
            elif seen[name] > 1:
                yield Problem(field, t("rule.duplicate", name=name))
            elif d.source is Source.PROMQL and kind == "dimensions" and name in RESERVED:
                yield Problem(field, t("rule.reservedLabel", name=name))
            elif name.lower() in ("and", "or"):
                yield Problem(field, t("rule.reservedWord", name=name))


def _rules(d: Definition) -> Iterator[Problem]:
    if not d.rules:
        yield Problem("rules", t("rule.addCondition"))
    ids = Counter(r.id for r in d.rules)
    names = Counter(r.name for r in d.rules)
    columns = [v.column for v in d.values]
    for i, rule in enumerate(d.rules):
        field = f"rules.{i}"
        if ids[rule.id] > 1:
            yield Problem(field, t("condition.duplicateId"))
        if not rule.name:
            yield Problem(field, t("condition.enterName"))
        elif names[rule.name] > 1:
            yield Problem(field, t("condition.duplicateName", rule=rule.name))
        try:
            parse(rule.expression, columns)
        except ExpressionError as exc:
            yield Problem(field, str(exc))


def _routes(d: Definition, channels: Collection[UUID]) -> Iterator[Problem]:
    rules, dimensions = {r.id for r in d.rules}, {x.column for x in d.dimensions}
    for i, route in enumerate(d.routes):
        field = f"routes.{i}"
        if route.channel_uuid is None:
            yield Problem(field, t("rule.chooseChannel"))
        elif route.channel_uuid not in channels:
            yield Problem(field, t("rule.channelGone"))
        if set(route.rules) - rules:
            yield Problem(field, t("rule.conditionGone"))
        if route.dimension and route.dimension not in dimensions:
            yield Problem(field, t("rule.noDimension", dimension=route.dimension))
        if route.dimension and not route.equals:
            yield Problem(field, t("rule.enterMatch"))


def changes(old: Definition | None, new: Definition) -> str:
    if old is None:
        return t("change.created")
    found: list[str] = []
    if old.name != new.name:
        found.append(t("change.renamed", before=old.name, after=new.name))
    if (old.source, old.query) != (new.source, new.query):
        found.append(t("change.query"))
    if old.every_minutes != new.every_minutes:
        found.append(
            t(
                "change.interval",
                before=old.every_minutes,
                after=new.every_minutes,
            )
        )
    if old.dimensions != new.dimensions:
        found.append(t("change.dimensions"))
    if old.values != new.values:
        found.append(t("change.values"))
    found += _rule_changes(old, new)
    if old.routes != new.routes:
        found.append(t("change.routes"))
    return joined(found) or t("change.none")


def _rule_changes(old: Definition, new: Definition) -> Iterator[str]:
    before = {r.id: r for r in old.rules}
    after = {r.id for r in new.rules}
    for rule in new.rules:
        was = before.get(rule.id)
        if was is None:
            yield t("change.conditionAdded", rule=rule.name, expression=rule.expression)
            continue
        if was.expression != rule.expression:
            yield t(
                "change.conditionEdited",
                rule=rule.name,
                before=was.expression,
                after=rule.expression,
            )
        if was.hold_minutes != rule.hold_minutes:
            yield t(
                "change.conditionHold",
                rule=rule.name,
                before=was.hold_minutes,
                after=rule.hold_minutes,
            )
        if was.name != rule.name:
            yield t("change.conditionRenamed", before=was.name, rule=rule.name)
    for rule in old.rules:
        if rule.id not in after:
            yield t("change.conditionRemoved", rule=rule.name)
