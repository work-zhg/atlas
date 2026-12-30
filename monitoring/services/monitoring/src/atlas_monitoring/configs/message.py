from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, tzinfo

from atlas_base import LOCALES, lined, listed, localize

from ..i18n import t
from ..rules import ExpressionError
from ..rules.text import amount
from .compile import condition_text
from .definition import Definition, Level

__all__ = [
    "LEVEL_TITLES",
    "Firing",
    "Message",
    "SystemFiring",
    "compose",
    "compose_system",
    "link_line",
    "object_name",
    "split_link",
]

MAX_OBJECTS = 15

LEVEL_TITLES = {Level.CRITICAL: t("level.critical"), Level.WARNING: t("level.warning")}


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

    def to(self, locale: str) -> Message:
        return Message(localize(self.title, locale), localize(self.body, locale))


def object_name(definition: Definition, labels: Mapping[str, str]) -> str:
    return " / ".join(labels.get(d.column) or "—" for d in definition.dimensions) or t(
        "object.whole"
    )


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
        numbers = listed(
            f"{v.title} {amount(number, v.unit)}"
            for v in definition.values
            if (number := firing.values.get(v.column)) is not None
        )
        lines.append(t("message.object", name=name, numbers=numbers) if numbers else name)
    if len(firings) > MAX_OBJECTS:
        lines.append(t("message.moreObjects", count=len(firings)))
    triggered = {f.rule_id for f in firings}
    for rule in definition.rules:
        if rule.id not in triggered:
            continue
        try:
            text = condition_text(definition, rule)
        except ExpressionError:
            text = rule.expression
        lines.append(t("message.condition", rule=rule.name, condition=text))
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
    lines: list[str] = [
        t(
            "message.since",
            summary=f.summary or name,
            since=f"{f.started_at.astimezone(timezone):%m-%d %H:%M}",
        )
        for f in firings[:MAX_OBJECTS]
    ]
    if len(firings) > MAX_OBJECTS:
        lines.append(t("message.moreAlerts", count=len(firings)))
    return _finish(name, lines, level, link=link, recovered=recovered)


def _finish(name: str, lines: list[str], level: Level, *, link: str, recovered: bool) -> Message:
    if link:
        lines.append(link_line(link))
    tag = t("message.resolved") if recovered else LEVEL_TITLES[level]
    return Message(t("message.title", tag=tag, name=name), lined(lines))


def link_line(url: str) -> str:
    return t("message.link", url=url)


def split_link(body: str) -> tuple[str, str]:
    rest, _, last = body.rpartition("\n")
    for locale in LOCALES:
        before = localize(link_line(""), locale)
        if rest and last.startswith((f"{before}http://", f"{before}https://")):
            return rest, last.removeprefix(before)
    return body, ""
