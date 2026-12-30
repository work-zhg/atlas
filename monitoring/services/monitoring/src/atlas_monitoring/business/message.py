from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from atlas_base import lined, listed

from ..configs import LEVEL_TITLES, Level, Message
from ..configs.message import link_line
from ..i18n import t
from .catalog import Found, Metric, spoken
from .definition import Picked, RuleDef, Span, Threshold, condition_text
from .figures import figure
from .model import BizAlert, EndReason

__all__ = [
    "Item",
    "about",
    "compose",
    "compose_alerts",
    "compose_rest",
    "only_names",
    "span_title",
    "title_of",
    "watching",
]

ITEMS_MAX = 20

_SPANS = {Span.DAY: t("business.yesterday"), Span.MONTH: t("business.thisMonth")}


@dataclass(frozen=True)
class Item:
    name: str
    value: float | None


def span_title(span: Span) -> str:
    return _SPANS[span]


def title_of(name: str, level: Level, *, recovered: bool = False) -> str:
    tag = t("message.resolved") if recovered else LEVEL_TITLES[level]
    return t("business.title", tag=tag, name=name)


def about(d: RuleDef, found: Found, level: Threshold) -> dict[str, object]:
    group = found.table.dimension(d.group) if d.group else None
    return {
        "metric": spoken(found.metric.title),
        "unit": spoken(found.metric.unit),
        "digits": found.metric.digits,
        "span": d.span.value,
        "group": spoken(group.title) if group else None,
        "op": level.op.value,
        "threshold": level.value,
    }


def only_names(only: Sequence[Picked]) -> str:
    return listed(p.name or p.key for p in only)


def watching(d: RuleDef, found: Found) -> list[str]:
    parts = [spoken(found.metric.title), span_title(d.span)]
    if group := found.table.dimension(d.group):
        parts.append(t("business.by", what=spoken(group.title)))
    if within := found.table.dimension(d.within):
        names = only_names(d.only)
        parts.append(t("business.within", what=spoken(within.title), names=names))
    return parts


def _shown(value: float | None, metric: Metric) -> str:
    if value is None:
        return t("business.whenFired")
    return figure(value, spoken(metric.unit), metric.digits)


def compose(
    d: RuleDef,
    found: Found,
    items: Sequence[Item],
    level: Level,
    day: date,
    *,
    link: str = "",
    ended: EndReason | None = None,
) -> Message:
    metric = found.metric
    title, span = spoken(metric.title), span_title(d.span)
    lines: list[str] = []
    if d.group:
        group = found.table.dimension(d.group)
        by = spoken(group.title) if group else d.group
        lines.append(t("business.byGroup", metric=title, span=span, group=by))
        lines += [
            t("business.item", name=i.name, number=_shown(i.value, metric))
            for i in items[:ITEMS_MAX]
        ]
        if len(items) > ITEMS_MAX:
            lines.append(t("business.moreItems", count=len(items) - ITEMS_MAX))
    else:
        number = _shown(items[0].value, metric)
        who = only_names(d.only)
        lines.append(
            t("business.onlyWhole", who=who, metric=title, span=span, number=number)
            if who
            else t("business.whole", metric=title, span=span, number=number)
        )
    limit = next((x for x in d.levels if x.level is level), d.levels[0])
    lines.append(t("business.condition", condition=condition_text(limit, metric)))
    if ended is EndReason.NEW_PERIOD:
        lines.append(t("business.newPeriod"))
    lines.append(t("business.dataUntil", day=day.isoformat()))
    if link:
        lines.append(link_line(link))
    return Message(title_of(d.name, level, recovered=ended is not None), lined(lines))


def compose_rest(count: int, link: str) -> Message:
    lines: list[str] = [t("business.restBody")]
    if link:
        lines.append(link_line(link))
    return Message(t("business.rest", count=count), lined(lines))


def compose_alerts(
    d: RuleDef, found: Found, alerts: Sequence[BizAlert], *, link: str, ended: EndReason | None
) -> Message:
    return compose(
        d,
        found,
        [Item(a.object_name, a.shown_value if ended else a.value) for a in alerts],
        Level(alerts[0].level),
        max(a.data_date for a in alerts),
        link=link,
        ended=ended,
    )
