"""PromCompiler：结构化查询 → PromQL，再把结果摆成行（c4-model/report/code-query.html）。

    按时间分组      一段时间切成格子（Grid），每条线每格一个数
    不按时间分组    时间范围最后一刻的值（「当前」）
    没有指标        最近一天出现过的取值（筛选器的可选项）

几个指标合成一次查询：每个指标的结果贴上一个编号标签，用 or 连起来。

★ 一格取什么由指标的汇总方式说：最大就是这一格里每 30 秒的采样中最大的那个。只看格子边上那一刻的话，
  两格之间的尖峰就漏掉了。
★ 筛选的值放在 label_replace 的参数里，不拼进 PromQL 的条件；指标自己的 PromQL 只有报表管理员能写。
★ 没有数的格子补空：线在那里断开，不会连成一条好像一直有数的直线。
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from ..connections import Series
from ..datasets import TIME_FIELD, DatasetDef, DataType, PromExpr
from .model import Condition, FailureCode, QueryFailure, ResultColumn, Scalar, StructuredQuery

__all__ = ["Grid", "PromCompiler", "PromPlan"]

#: 多久采集一次（秒）：一格不比它窄，看一格里的最大值时也按它一个个看
SCRAPE_S = 30
#: 一条线最多多少个点：再多屏幕上也分不开
MAX_POINTS = 300
#: 一格能取的宽度（秒）
STEPS = (30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400)
#: 一条序列一次最多看多少个采样；15 天、30 秒一个是 43200 个，更长的范围才隔着看
MAX_SAMPLES = 45_000
#: 没有时间条件时看多久
DEFAULT_SPAN = timedelta(hours=1)
#: 「当前」按多少秒取整：几个人一起看时查的是同一刻，结果能共用
INSTANT_ALIGN_S = 15
#: 指标编号贴在这个标签上
_TAG = "__metric__"


@dataclass(frozen=True)
class Grid:
    """一段时间切成的格子：第 i 格从 start + i × step 开始。"""

    start: int
    step: int
    count: int

    @classmethod
    def over(cls, start: datetime, end: datetime) -> Grid:
        """按本地时间对齐：一格两小时就是 0 点、2 点……不是从「现在」往回数。"""
        lo, hi = start.timestamp(), end.timestamp()
        span = hi - lo
        day = STEPS[-1]
        step = next(
            (s for s in STEPS if span <= s * MAX_POINTS), math.ceil(span / MAX_POINTS / day) * day
        )
        offset = int((start.utcoffset() or timedelta()).total_seconds())
        first = math.floor((lo + offset) / step) * step - offset
        return cls(first, step, max(1, math.ceil((hi - first) / step)))

    @property
    def end(self) -> int:
        return self.start + self.step * self.count

    @property
    def resolution(self) -> int:
        """一格里隔多少秒看一个采样。"""
        samples = self.step * self.count / SCRAPE_S
        return SCRAPE_S * max(1, math.ceil(samples / MAX_SAMPLES))

    def index(self, at: float) -> int:
        """Prometheus 给的时间是一格的结束 → 第几格。"""
        return round((at - self.start) / self.step) - 1

    def texts(self, like: datetime) -> list[str]:
        """每一格的开始时间，写成本地时间。"""
        fmt = "%Y-%m-%d %H:%M:%S" if self.step % 60 else "%Y-%m-%d %H:%M"
        return [
            datetime.fromtimestamp(self.start + i * self.step, like.tzinfo).strftime(fmt)
            for i in range(self.count)
        ]


@dataclass(frozen=True)
class PromPlan:
    """一次要发的查询，和结果怎么摆。"""

    promql: str
    columns: list[ResultColumn]
    #: 每个维度对应的标签；None 是时间
    dims: tuple[str | None, ...]
    metrics: int
    #: 按时间分组才有
    grid: Grid | None
    #: 不按时间分组时，看哪一刻
    at: int
    now: datetime

    @property
    def cache_key(self) -> dict[str, Any]:
        window = (
            [self.grid.start, self.grid.step, self.grid.count] if self.grid is not None else self.at
        )
        return {"promql": self.promql, "window": window}

    def rows(self, series: Sequence[Series], q: StructuredQuery) -> tuple[list[list[Scalar]], bool]:
        """→ (行, 有没有截掉)。截的时候整条线一起截，不会剩半条。"""
        lines: dict[tuple[str | None, ...], list[list[float | None]]] = {}
        cells = self.grid.count if self.grid else 1
        names = [d for d in self.dims if d is not None]
        for s in series:
            key = tuple(s.labels.get(n) or None for n in names)
            line = lines.setdefault(key, [[None] * self.metrics for _ in range(cells)])
            if not self.metrics:
                continue
            slot = int(s.labels.get(_TAG, "0"))
            for at, value in s.points:
                i = self.grid.index(at) if self.grid else 0
                if 0 <= i < cells:
                    line[i][slot] = value
        if not lines and not self.dims:
            # 一个数的图：没有数也给一行空的，和关系库一样
            lines[()] = [[None] * self.metrics]
        order = sorted(lines, key=lambda k: tuple(v or "" for v in k))
        room = max(1, q.limit // cells)
        wanted = min(q.top or len(order), len(order))
        keep = min(wanted, room)
        # 自己要的「最高 N 条」不算截掉；放不下才算
        truncated = wanted > room
        if self.metrics and len(order) > keep:
            highest = sorted(order, key=lambda k: -_peak(lines[k]))[:keep]
            order = [k for k in order if k in set(highest)]
        texts = self.grid.texts(self.now) if self.grid else [None]
        out: list[list[Scalar]] = []
        for i, text in enumerate(texts):
            for key in order:
                rest = iter(key)
                dims: list[Scalar] = [text if d is None else next(rest) for d in self.dims]
                out.append([*dims, *lines[key][i]])
        if q.sort is not None:
            _sort(out, q.sort.by, q.sort.dir, len(self.dims))
        return out[: q.limit], truncated


def _peak(line: list[list[float | None]]) -> float:
    return max((cell[0] for cell in line if cell[0] is not None), default=-math.inf)


def _sort(rows: list[list[Scalar]], by: str, direction: Literal["asc", "desc"], dims: int) -> None:
    """空的总在最后，不管升序降序。"""
    at = int(by[1:]) + (0 if by[0] == "d" else dims)

    def value(row: list[Scalar]) -> Any:
        return row[at]

    known = [r for r in rows if r[at] is not None]
    empty = [r for r in rows if r[at] is None]
    rows[:] = [*sorted(known, key=value, reverse=direction == "desc"), *empty]


class PromCompiler:
    """结构化查询 → 一句 PromQL。"""

    @staticmethod
    def compile(
        defn: DatasetDef,
        q: StructuredQuery,
        conditions: Sequence[Condition],
        now: datetime,
        *,
        extra: PromExpr | None = None,
    ) -> PromPlan:
        """extra：指标试算时还没保存的那一句。"""
        where = [c for c in (*q.filters, *conditions) if c.op != "range"]
        start, end = _window([c for c in (*q.filters, *conditions) if c.op == "range"], now)
        columns: list[ResultColumn] = []
        for i, d in enumerate(q.dims):
            kind: Literal["dim", "time"] = "time" if d.field == TIME_FIELD else "dim"
            label = defn.label(d.field)
            columns.append(ResultColumn(key=f"d{i}", kind=kind, label=label, field=d.field))
        exprs: list[PromExpr] = []
        for j, m in enumerate(q.metrics):
            md = defn.metrics[m]
            assert isinstance(md.expr, PromExpr)
            exprs.append(md.expr)
            columns.append(
                ResultColumn(
                    key=f"m{j}", kind="metric", label=md.name, metric=m, data_type=md.data_type
                )
            )
        if extra is not None:
            exprs.append(extra)
            columns.append(
                ResultColumn(key="m0", kind="metric", label="试算", data_type=DataType.DECIMAL)
            )
        dims = tuple(None if d.field == TIME_FIELD else d.field for d in q.dims)
        labels = ", ".join(d for d in dims if d is not None)
        grid = Grid.over(start, end) if None in dims else None
        if exprs:
            parts = [
                f'label_replace({_metric(e, labels, where, grid)}, "{_TAG}", "{j}", "", "")'
                for j, e in enumerate(exprs)
            ]
        else:
            parts = [
                _seen(e.expr, labels, where)
                for e in defn.metrics.values()
                if isinstance(e.expr, PromExpr)
            ]
        return PromPlan(
            promql="\nor\n".join(parts) or "vector(0) < 0",
            columns=columns,
            dims=dims,
            metrics=len(exprs),
            grid=grid,
            at=int(end.timestamp()) // INSTANT_ALIGN_S * INSTANT_ALIGN_S,
            now=now,
        )


def _window(ranges: Sequence[Condition], now: datetime) -> tuple[datetime, datetime]:
    """几个时间条件的交集；没有就是最近一小时。结束不晚于现在。"""
    lows = [_at(c.values[0], now) for c in ranges if c.values and c.values[0]]
    highs = [_at(c.values[1], now) for c in ranges if len(c.values) > 1 and c.values[1]]
    end = min([*highs, now])
    start = max(lows) if lows else end - DEFAULT_SPAN
    if start >= end:
        raise QueryFailure(FailureCode.BAD_QUERY, "时间范围里还没有数据：开始时间要早于结束时间")
    return start, end


def _at(value: Scalar, now: datetime) -> datetime:
    """没写时区的按平台的时区。"""
    at = datetime.fromisoformat(str(value))
    return at.astimezone(now.tzinfo or UTC) if at.tzinfo else at.replace(tzinfo=now.tzinfo)


def _metric(expr: PromExpr, labels: str, where: Sequence[Condition], grid: Grid | None) -> str:
    now = f"{expr.rollup.value} by ({labels}) ({_filtered(expr, where)})"
    if grid is None:
        return now
    return f"{expr.rollup.over_time}_over_time(({now})[{grid.step}s:{grid.resolution}s])"


def _seen(expr: PromExpr, labels: str, where: Sequence[Condition]) -> str:
    """最近一天每半小时看一眼，加上现在：刚停掉的也选得到。"""
    now = f"group by ({labels}) ({_filtered(expr, where)})"
    return f"max_over_time(({now})[1d:30m]) or {now}"


def _filtered(expr: PromExpr, where: Sequence[Condition]) -> str:
    # 换行：指标的最后一行可能是注释
    out = f"(\n{expr.promql}\n)"
    for c in where:
        values = [str(v) for v in c.values if v is not None]
        if not values:
            continue
        # 每个选中的值造一条只带这个标签的序列，和它对得上的才留下
        picked = " or ".join(
            f'label_replace(vector(1), "{c.field}", {_quote(v)}, "", "")' for v in values
        )
        out = f"({out} {'and' if c.op == 'in' else 'unless'} on ({c.field}) ({picked}))"
    return out


def _quote(value: str) -> str:
    """PromQL 的字符串和 JSON 的写法一样；$ 在 label_replace 里是引用分组，要写两个。"""
    return json.dumps(value.replace("$", "$$"), ensure_ascii=False)
