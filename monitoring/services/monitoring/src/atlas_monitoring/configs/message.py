from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, tzinfo

from ..rules import ExpressionError
from ..rules.text import amount
from .compile import condition_text
from .definition import Definition, Level

__all__ = [
    "Firing",
    "Message",
    "SystemFiring",
    "compose",
    "compose_system",
    "object_name",
    "split_link",
]

MAX_OBJECTS = 15
_LINK = "查看："

_LEVEL = {Level.CRITICAL: "严重", Level.WARNING: "警告"}


@dataclass(frozen=True)
class Firing:
    rule_id: str
    labels: Mapping[str, str]
    values: Mapping[str, float | None]


@dataclass(frozen=True)
class SystemFiring:
    summary: str
    started_at: datetime


@dataclass(frozen=True)
class Message:
    title: str
    body: str


def object_name(definition: Definition, labels: Mapping[str, str]) -> str:
    return " / ".join(labels.get(d.column) or "—" for d in definition.dimensions) or "全平台"


def compose(
    definition: Definition,
    firings: Sequence[Firing],
    level: Level,
    *,
    link: str = "",
    recovered: bool = False,
) -> Message:
    lines: list[str] = []
    for firing in firings[:MAX_OBJECTS]:
        name = object_name(definition, firing.labels)
        numbers = "，".join(
            f"{v.title} {amount(number, v.unit)}"
            for v in definition.values
            if (number := firing.values.get(v.column)) is not None
        )
        lines.append(f"{name}：{numbers}" if numbers else name)
    if len(firings) > MAX_OBJECTS:
        lines.append(f"……共 {len(firings)} 个对象")
    triggered = {f.rule_id for f in firings}
    for rule in definition.rules:
        if rule.id not in triggered:
            continue
        try:
            text = condition_text(definition, rule)
        except ExpressionError:
            text = rule.expression
        lines.append(f"触发条件（{rule.name}）：{text}")
    return _finish(definition.name, lines, level, link=link, recovered=recovered)


def compose_system(
    name: str,
    firings: Sequence[SystemFiring],
    level: Level,
    *,
    timezone: tzinfo,
    link: str = "",
    recovered: bool = False,
) -> Message:
    lines = [
        f"{f.summary or name}（从 {f.started_at.astimezone(timezone):%m-%d %H:%M} 起）"
        for f in firings[:MAX_OBJECTS]
    ]
    if len(firings) > MAX_OBJECTS:
        lines.append(f"……共 {len(firings)} 条")
    return _finish(name, lines, level, link=link, recovered=recovered)


def _finish(name: str, lines: list[str], level: Level, *, link: str, recovered: bool) -> Message:
    if link:
        lines.append(f"{_LINK}{link}")
    tag = "已恢复" if recovered else _LEVEL[level]
    return Message(f"【{tag}】{name}", "\n".join(lines))


def split_link(body: str) -> tuple[str, str]:
    rest, _, last = body.rpartition("\n")
    if rest and last.startswith((f"{_LINK}http://", f"{_LINK}https://")):
        return rest, last.removeprefix(_LINK)
    return body, ""
