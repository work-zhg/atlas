from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, TypedDict

from ..datasets import DatasetDef, FieldKind, TimeGrain
from ..i18n import t
from ..naming import PRESETS
from ..query import Condition
from .model import BoardFilter, FilterKind

__all__ = ["Binding", "FilterBinding", "SkippedFilter", "time_range"]

MONTH_PRESETS = {
    "ytd": t("time.thisYear"),
    "l12": t("time.last12Months"),
    "l6": t("time.last6Months"),
    "lm": t("time.lastMonth"),
    "tm": t("time.thisMonth"),
    "ly": t("time.lastYear"),
    "all": t("time.all"),
}
DAY_PRESETS = {
    "l7": t("time.last7Days"),
    "l14": t("time.last14Days"),
    "l30": t("time.last30Days"),
    "yd": t("time.yesterday"),
    "td": t("time.today"),
    "all": t("time.all"),
}
MINUTE_PRESETS = {
    "1h": t("time.past1Hour"),
    "24h": t("time.past24Hours"),
    "7d": t("time.past7Days"),
    "15d": t("time.past15Days"),
}
_SPANS = {
    "1h": timedelta(hours=1),
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
    "15d": timedelta(days=15),
}
_GRAIN_CLASH = {
    TimeGrain.MINUTE: t("filter.minuteData"),
    TimeGrain.DAY: t("filter.dayData"),
    TimeGrain.MONTH: t("filter.monthData"),
}


def _month_start(d: date, add: int = 0) -> date:
    y, m = divmod(d.month - 1 + add, 12)
    return date(d.year + y, m + 1, 1)


def _parse_point(text: str, *, end: bool, grain: str) -> date:
    text = str(text).strip()
    if len(text) == 7:
        d = date.fromisoformat(text + "-01")
        return _month_start(d, 1) if end else d
    d = date.fromisoformat(text[:10])
    if end:
        return _month_start(d, 1) if grain == "month" else d + timedelta(days=1)
    return _month_start(d) if grain == "month" else d


def _span(value: Any, now: datetime) -> tuple[datetime, datetime] | None:
    if isinstance(value, dict):
        if not value.get("from"):
            return None
        start = datetime.fromisoformat(str(value["from"])[:16])
        stop = datetime.fromisoformat(str(value["to"])[:16]) if value.get("to") else None
        end = stop.replace(tzinfo=now.tzinfo) + timedelta(minutes=1) if stop else now
        return start.replace(tzinfo=now.tzinfo), end
    span = _SPANS.get(str(value))
    return (now - span, now) if span else None


def time_range(grain: str, value: Any, now: datetime) -> tuple[date, date] | None:
    if grain == TimeGrain.MINUTE:
        return _span(value, now)
    if value is None or value == "all":
        return None
    today = now.date()
    if isinstance(value, dict):
        start = value.get("from")
        stop = value.get("to")
        if not start and not stop:
            return None
        lo = _parse_point(start, end=False, grain=grain) if start else date(1900, 1, 1)
        hi = _parse_point(stop, end=True, grain=grain) if stop else date(9999, 1, 1)
        return lo, hi
    this_month = _month_start(today)
    if grain == "month":
        match value:
            case "ytd":
                return date(today.year, 1, 1), _month_start(today, 1)
            case "l12":
                return _month_start(today, -11), _month_start(today, 1)
            case "l6":
                return _month_start(today, -5), _month_start(today, 1)
            case "lm":
                return _month_start(today, -1), this_month
            case "tm":
                return this_month, _month_start(today, 1)
            case "ly":
                return date(today.year - 1, 1, 1), date(today.year, 1, 1)
    else:
        tomorrow = today + timedelta(days=1)
        match value:
            case "l7":
                return today - timedelta(days=6), tomorrow
            case "l14":
                return today - timedelta(days=13), tomorrow
            case "l30":
                return today - timedelta(days=29), tomorrow
            case "yd":
                return today - timedelta(days=1), today
            case "td":
                return today, tomorrow
    return None


class SkippedFilter(TypedDict):
    """对这张图不起作用的一个筛选器，和原因。"""

    filter: str
    title: str
    reason: str


@dataclass
class Binding:
    conditions: list[Condition] = field(default_factory=list)
    skipped: list[SkippedFilter] = field(default_factory=list)


class FilterBinding:
    @staticmethod
    def bind(
        filters: list[BoardFilter],
        values: dict[str, Any],
        chart_key: str | None,
        defn: DatasetDef,
        now: datetime,
        preset: str | None = None,
    ) -> Binding:
        out = Binding()
        for f in filters:
            fid, title = str(f.filter_uuid), PRESETS.shown(f.title, preset)
            value = values.get(fid, (f.props or {}).get("default"))
            links = f.links or {}
            target = links.get(chart_key) if chart_key is not None else None
            if chart_key is not None and chart_key in links and target is None:
                out.skipped.append({"filter": fid, "title": title, "reason": t("filter.notLinked")})
                continue
            if f.kind == FilterKind.TIME.value:
                grain = (f.props or {}).get("grain", "month")
                code = target or defn.time_field
                if code is None or code not in defn.fields:
                    out.skipped.append(
                        {"filter": fid, "title": title, "reason": t("filter.noTimeField")}
                    )
                    continue
                if target is None and defn.time_grain and defn.time_grain != grain:
                    out.skipped.append(
                        {
                            "filter": fid,
                            "title": title,
                            "reason": _GRAIN_CLASH[defn.time_grain],
                        }
                    )
                    continue
                rng = time_range(grain, value, now)
                if rng is not None:
                    out.conditions.append(
                        Condition(
                            field=code,
                            op="range",
                            values=[rng[0].isoformat(), rng[1].isoformat()],
                            source="board",
                        )
                    )
                continue
            code = target or f.field_code
            fd = defn.fields.get(code or "")
            if fd is None or fd.kind == FieldKind.NUMBER.value:
                out.skipped.append(
                    {
                        "filter": fid,
                        "title": title,
                        "reason": t("filter.noField", field=title),
                    }
                )
                continue
            picked = (
                [v for v in (value or []) if v is not None]
                if isinstance(value, list)
                else ([value] if value not in (None, "") else [])
            )
            if picked:
                out.conditions.append(
                    Condition(field=fd.code, op="in", values=picked, source="board")
                )
        return out
