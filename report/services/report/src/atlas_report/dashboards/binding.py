"""FilterBinding：把看板当前的筛选值变成一张图的条件（c4-model/report/code-dashboards.html）。

    时间   作用在这张图数据集的时间字段上；按月更新的数据集只认按月的筛选、按日的只认按日的、
           指标库的只认选到分钟的，
           粒度对不上的图不受影响
    维度   默认按字段编码自动关联：数据集有这个字段就加条件，没有的不受影响（标题旁提示）；
           筛选器属性里可以逐张改成别的字段（links[图] = 字段编码），或者不关联（links[图] = null）

放在服务端：浏览器取数、导出数据、第二期定时推送都按同一个规则落条件。看的人改的值只随请求带来，不存。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, TypedDict

from ..datasets import DatasetDef, FieldKind, TimeGrain
from ..query import Condition
from .model import BoardFilter, FilterKind

__all__ = ["Binding", "FilterBinding", "SkippedFilter", "time_range"]

#: 时间筛选的常用范围（按月 / 按日 / 选到分钟）
MONTH_PRESETS = {
    "ytd": "今年",
    "l12": "近 12 个月",
    "l6": "近 6 个月",
    "lm": "上个月",
    "tm": "本月",
    "ly": "去年",
    "all": "全部",
}
DAY_PRESETS = {
    "l7": "近 7 天",
    "l14": "近 14 天",
    "l30": "近 30 天",
    "yd": "昨天",
    "td": "今天",
    "all": "全部",
}
MINUTE_PRESETS = {
    "1h": "最近 1 小时",
    "24h": "最近 24 小时",
    "7d": "最近 7 天",
    "15d": "最近 15 天",
}
_SPANS = {
    "1h": timedelta(hours=1),
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
    "15d": timedelta(days=15),
}
_GRAIN_TEXT = {TimeGrain.MINUTE: "分钟", TimeGrain.DAY: "日", TimeGrain.MONTH: "月"}


def _month_start(d: date, add: int = 0) -> date:
    y, m = divmod(d.month - 1 + add, 12)
    return date(d.year + y, m + 1, 1)


def _parse_point(text: str, *, end: bool, grain: str) -> date:
    """2026-03（按月）或 2026-03-05（按日）。end：起止的「止」含当期，换成下一期第一天。"""
    text = str(text).strip()
    if len(text) == 7:
        d = date.fromisoformat(text + "-01")
        return _month_start(d, 1) if end else d
    d = date.fromisoformat(text[:10])
    if end:
        return _month_start(d, 1) if grain == "month" else d + timedelta(days=1)
    return _month_start(d) if grain == "month" else d


def _span(value: Any, now: datetime) -> tuple[datetime, datetime] | None:
    """选到分钟的：最近多久，或 {from, to}（2026-12-25T10:30，平台时区；含「止」那一分钟）。"""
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
    """→ [起, 止)；None = 不限（全部）。value 是常用范围的 id，或 {from, to}（含两端）。
    now：平台时区的现在；「今年」「近 7 天」按它的日期算。"""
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
    #: 不受影响的筛选器，图标题旁提示
    skipped: list[SkippedFilter] = field(default_factory=list)


class FilterBinding:
    """看板当前的筛选值 → 一张图的条件；没关联上的写明原因。"""

    @staticmethod
    def bind(
        filters: list[BoardFilter],
        values: dict[str, Any],
        chart_key: str | None,
        defn: DatasetDef,
        now: datetime,
    ) -> Binding:
        """chart_key：已保存的图的 chart_uuid（逐张改的关联按它查）；编辑器里没保存的新图为空，
        按自动关联。"""
        out = Binding()
        for f in filters:
            fid = str(f.filter_uuid)
            value = values.get(fid, (f.props or {}).get("default"))
            links = f.links or {}
            target = links.get(chart_key) if chart_key is not None else None
            if chart_key is not None and chart_key in links and target is None:
                out.skipped.append(
                    {"filter": fid, "title": f.title, "reason": "这张图没有关联这个筛选器"}
                )
                continue
            if f.kind == FilterKind.TIME.value:
                grain = (f.props or {}).get("grain", "month")
                code = target or defn.time_field
                if code is None or code not in defn.fields:
                    out.skipped.append(
                        {"filter": fid, "title": f.title, "reason": "数据集没有时间字段"}
                    )
                    continue
                if target is None and defn.time_grain and defn.time_grain != grain:
                    text = _GRAIN_TEXT[defn.time_grain]
                    out.skipped.append(
                        {
                            "filter": fid,
                            "title": f.title,
                            "reason": f"数据是按{text}更新的，粒度对不上",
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
                    {"filter": fid, "title": f.title, "reason": f"数据集没有「{f.title}」这个字段"}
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
