from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from ..connections import Series
from ..datasets import TIME_FIELD, DatasetDef, DataType, PromExpr
from ..i18n import t
from .model import Condition, FailureCode, QueryFailure, ResultColumn, Scalar, StructuredQuery

__all__ = ["Grid", "PromCompiler", "PromPlan"]

SCRAPE_S = 30
MAX_POINTS = 300
STEPS = (30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400)
MAX_SAMPLES = 45_000
DEFAULT_SPAN = timedelta(hours=1)
INSTANT_ALIGN_S = 15
_TAG = "__metric__"


@dataclass(frozen=True)
class Grid:
    start: int
    step: int
    count: int

    @classmethod
    def over(cls, start: datetime, end: datetime) -> Grid:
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
        samples = self.step * self.count / SCRAPE_S
        return SCRAPE_S * max(1, math.ceil(samples / MAX_SAMPLES))

    def index(self, at: float) -> int:
        return round((at - self.start) / self.step) - 1

    def texts(self, like: datetime) -> list[str]:
        fmt = "%Y-%m-%d %H:%M:%S" if self.step % 60 else "%Y-%m-%d %H:%M"
        return [
            datetime.fromtimestamp(self.start + i * self.step, like.tzinfo).strftime(fmt)
            for i in range(self.count)
        ]


@dataclass(frozen=True)
class PromPlan:
    promql: str
    columns: list[ResultColumn]
    dims: tuple[str | None, ...]
    metrics: int
    grid: Grid | None
    at: int
    now: datetime

    @property
    def cache_key(self) -> dict[str, Any]:
        window = (
            [self.grid.start, self.grid.step, self.grid.count] if self.grid is not None else self.at
        )
        return {"promql": self.promql, "window": window}

    def rows(self, series: Sequence[Series], q: StructuredQuery) -> tuple[list[list[Scalar]], bool]:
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
            lines[()] = [[None] * self.metrics]
        order = sorted(lines, key=lambda k: tuple(v or "" for v in k))
        room = max(1, q.limit // cells)
        wanted = min(q.top or len(order), len(order))
        keep = min(wanted, room)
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
    at = int(by[1:]) + (0 if by[0] == "d" else dims)

    def value(row: list[Scalar]) -> Any:
        return row[at]

    known = [r for r in rows if r[at] is not None]
    empty = [r for r in rows if r[at] is None]
    rows[:] = [*sorted(known, key=value, reverse=direction == "desc"), *empty]


class PromCompiler:
    @staticmethod
    def compile(
        defn: DatasetDef,
        q: StructuredQuery,
        conditions: Sequence[Condition],
        now: datetime,
        *,
        extra: PromExpr | None = None,
    ) -> PromPlan:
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
                ResultColumn(
                    key="m0", kind="metric", label=t("query.trial"), data_type=DataType.DECIMAL
                )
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
    lows = [_at(c.values[0], now) for c in ranges if c.values and c.values[0]]
    highs = [_at(c.values[1], now) for c in ranges if len(c.values) > 1 and c.values[1]]
    end = min([*highs, now])
    start = max(lows) if lows else end - DEFAULT_SPAN
    if start >= end:
        raise QueryFailure(FailureCode.BAD_QUERY, t("query.badRange"))
    return start, end


def _at(value: Scalar, now: datetime) -> datetime:
    at = datetime.fromisoformat(str(value))
    return at.astimezone(now.tzinfo or UTC) if at.tzinfo else at.replace(tzinfo=now.tzinfo)


def _metric(expr: PromExpr, labels: str, where: Sequence[Condition], grid: Grid | None) -> str:
    now = f"{expr.rollup.value} by ({labels}) ({_filtered(expr, where)})"
    if grid is None:
        return now
    return f"{expr.rollup.over_time}_over_time(({now})[{grid.step}s:{grid.resolution}s])"


def _seen(expr: PromExpr, labels: str, where: Sequence[Condition]) -> str:
    now = f"group by ({labels}) ({_filtered(expr, where)})"
    return f"max_over_time(({now})[1d:30m]) or {now}"


def _filtered(expr: PromExpr, where: Sequence[Condition]) -> str:
    out = f"(\n{expr.promql}\n)"
    for c in where:
        values = [str(v) for v in c.values if v is not None]
        if not values:
            continue
        picked = " or ".join(
            f'label_replace(vector(1), "{c.field}", {_quote(v)}, "", "")' for v in values
        )
        out = f"({out} {'and' if c.op == 'in' else 'unless'} on ({c.field}) ({picked}))"
    return out


def _quote(value: str) -> str:
    return json.dumps(value.replace("$", "$$"), ensure_ascii=False)
