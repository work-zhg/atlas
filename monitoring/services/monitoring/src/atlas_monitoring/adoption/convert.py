from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID

from atlas_dataviews import literal, quoted, spoken

from ..i18n import t
from ..rules import (
    CONDITIONS_MAX,
    Column,
    ColumnKind,
    Condition,
    Level,
    Remind,
    RuleDef,
    Window,
)
from ..rules.promql import VALUE
from ..rules.text import figure

__all__ = ["Unconvertible", "from_metric", "from_platform", "old_about", "old_object_key"]

type Json = Mapping[str, Any]


class Unconvertible(Exception):
    pass


def from_platform(d: Json, ops: UUID, channels: Mapping[UUID, UUID]) -> RuleDef:
    values = d.get("values") or []
    if not values:
        raise Unconvertible
    first = values[0]
    column = str(first["column"])
    routes: list[Json] = d.get("routes") or []
    found: dict[tuple[str, Level, int], list[UUID]] = {}
    for rule in d.get("rules") or []:
        when = re.sub(rf"\b{re.escape(column)}\b", VALUE, str(rule.get("expression") or ""))
        hold = int(rule.get("hold_minutes") or 0)
        for extra, level, channel in _routed(rule["id"], routes):
            target = channels.get(UUID(channel), ops) if channel else ops
            key = (f"({when}) and {extra}" if extra else when, level, hold)
            held = found.setdefault(key, [])
            if target not in held:
                held.append(target)
    if not found or len(found) > CONDITIONS_MAX:
        raise Unconvertible
    return RuleDef(
        name=d["name"],
        query=str(d.get("query") or ""),
        columns=[
            *(
                Column(name=x["column"], kind=ColumnKind.TEXT, title=x.get("name") or None)
                for x in d.get("dimensions") or []
            ),
            Column(name=VALUE, title=first.get("name") or column, unit=first.get("unit") or ""),
        ],
        conditions=[
            Condition(when=when, level=level, hold_minutes=hold, channels=targets)
            for (when, level, hold), targets in found.items()
        ],
        remind=Remind.NEVER
        if routes and all(r.get("repeat") == "once" for r in routes)
        else Remind.DAILY,
        window=Window.ANYTIME if any(r.get("hours") == "any" for r in routes) else Window.DAYTIME,
    )


def _routed(rule_id: str, routes: Sequence[Json]) -> list[tuple[str, Level, str | None]]:
    mine = [r for r in routes if not r.get("rules") or rule_id in r["rules"]]
    out: list[tuple[str, Level, str | None]] = []
    named = []
    for route in mine:
        extra = ""
        if column := route.get("dimension"):
            said = str(route.get("equals") or "").replace("'", "''")
            extra = f"{column} == '{said}'"
            named.append(f"{column} != '{said}'")
        out.append((extra, Level(route.get("level") or "warning"), route.get("channel_uuid")))
    if len(named) == len(mine):
        out.append((" and ".join(named), Level.WARNING, None))
    return out


def _metric(catalog: Json, key: str) -> tuple[Json, Json]:
    for table in catalog.get("tables") or []:
        for metric in table["metrics"]:
            if metric["key"] == key:
                return table, metric
    raise Unconvertible


def _dimension(table: Json, key: str) -> Json:
    found = next((x for x in table.get("dimensions") or [] if x["key"] == key), None)
    if found is None:
        raise Unconvertible
    return found


def _amount(metric: Json, *, whole: bool) -> str:
    def total(columns: Sequence[str]) -> str:
        return " + ".join(f"SUM({quoted(c)})" for c in columns)

    said = total(metric["add"])
    if metric.get("subtract"):
        said = f"{said} - ({total(metric['subtract'])})"
    times = Decimal(str(metric.get("times") or 1))
    if metric.get("per"):
        said = f"({said}) / NULLIF({total(metric['per'])}, 0)"
    if times != 1:
        said = f"({said}) * {times:f}"
    if whole and not metric.get("per"):
        said = f"COALESCE({said}, 0)"
    return f"ROUND({said}, {int(metric.get('digits') or 0)})"


def from_metric(d: Json, catalog: Json) -> RuleDef:
    table, metric = _metric(catalog, d["metric"])
    day = quoted(table.get("date") or "biz_date")
    yesterday = "DATE_SUB(CURDATE(), INTERVAL 1 DAY)"
    monthly = d.get("span", "month") == "month"
    where = [
        f"{day} >= DATE_TRUNC('month', {yesterday})" if monthly else f"{day} >= {yesterday}",
        f"{day} < CURDATE()",
    ]
    if within := d.get("within"):
        keys = sorted({p["key"] for p in d.get("only") or []})
        if not keys:
            raise Unconvertible
        column = quoted(_dimension(table, within)["id"])
        where.append(f"{column} IN ({', '.join(literal(k) for k in keys)})")
    name, picked, group = metric["key"], [], ""
    if by := d.get("group"):
        dimension = _dimension(table, by)
        found = quoted(dimension["id"])
        picked.append(found)
        if dimension["name"] != dimension["id"]:
            shown = quoted(dimension["name"])
            picked.append(f"MAX({shown}) AS {shown}")
        group = f"\nGROUP BY {found}"
    picked.append(f"{_amount(metric, whole=not group)} AS {quoted(name)}")
    sql = (
        f"SELECT {', '.join(picked)}\nFROM {quoted(table['table'])}\n"
        f"WHERE {'\n  AND '.join(where)}{group}"
    )
    return RuleDef(
        name=d.get("name") or "",
        query=sql,
        columns=[Column(name=name, titles=metric["title"], units=metric["unit"])],
        conditions=[
            Condition(
                when=f"{name} {'<' if x['op'] == 'below' else '>'} {_plain(x.get('value'))}",
                level=Level(x["level"]),
                channels=[UUID(str(c)) for c in x.get("channels") or []],
            )
            for x in d["levels"]
        ],
        remind=Remind(d.get("remind") or "daily"),
        window=Window(d.get("window") or "daytime"),
        tell_recovery=bool(d.get("tell_recovery", True)),
    )


def _plain(value: float | None) -> str:
    if value is None:
        raise Unconvertible
    return f"{Decimal(str(value)):f}"


def old_object_key(d: Json, catalog: Json, key: str) -> str:
    if not key or not d.get("group"):
        return ""
    table, _ = _metric(catalog, d["metric"])
    return f"{_dimension(table, d['group'])['id']}={key}"


def old_about(about: Json, value: float | None) -> dict[str, str]:
    title, unit = _said(about.get("metric")), _said(about.get("unit"))
    limit = about.get("threshold")
    sign = "<" if about.get("op") == "below" else ">"
    number = figure(value, unit) if value is not None else ""
    return {
        "value": number,
        "condition": t("condition.pair", left=title, sign=sign, right=figure(limit, unit))
        if limit is not None
        else "",
    }


def _said(wording: Any) -> str:
    return spoken(wording) if isinstance(wording, dict) else str(wording or "")
