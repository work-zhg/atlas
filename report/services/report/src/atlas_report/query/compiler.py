from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from ..connections import SqlWriter
from ..datasets import WHOLE, DatasetDef, FieldKind, MetricExpr, metric_sql
from .model import Condition, ResultColumn, StructuredQuery

__all__ = ["Compiled", "SqlCompiler"]


@dataclass(frozen=True)
class Compiled:
    sql: str
    params: list[Any]
    columns: list[ResultColumn]
    width: int


def coerce(db_type: str, value: Any) -> Any:
    if value is None:
        return None
    t = db_type.lower()
    try:
        if t.startswith(("date", "timestamp")):
            return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])
        if WHOLE.match(t):
            return int(value)
        if t == "number":
            return Decimal(str(value)) if not isinstance(value, bool) else int(value)
        if any(k in t for k in ("numeric", "decimal", "money")):
            return Decimal(str(value))
        if any(k in t for k in ("double", "float", "real")):
            return float(value)
        if t.startswith("bool"):
            return value if isinstance(value, bool) else str(value).lower() in ("true", "1", "t")
    except (ValueError, InvalidOperation):
        return str(value)
    return str(value)


def _iso(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


class SqlCompiler:
    @staticmethod
    def compile(
        defn: DatasetDef,
        q: StructuredQuery,
        conditions: Sequence[Condition],
        w: SqlWriter,
        inner: str,
        *,
        limit: int,
    ) -> Compiled:
        select: list[str] = []
        order_cols: list[str] = []
        columns: list[ResultColumn] = []
        dim_order: list[str] = []
        default_grain = defn.time_grain or "month"
        for i, d in enumerate(q.dims):
            f = defn.fields[d.field]
            col = w.quote(f.code)
            kind: Literal["dim", "time"]
            if f.kind == FieldKind.TIME:
                value = w.time_bucket(col, d.grain or default_grain)
                kind = "time"
            else:
                value, kind = col, "dim"
            select.append(f"{value} AS {w.quote(f'd{i}')}")
            columns.append(ResultColumn(key=f"d{i}", kind=kind, label=f.label, field=f.code))
            if f.order_by:
                order_cols.append(f"MIN({w.quote(f.order_by)}) AS {w.quote(f'o{i}')}")
                dim_order.append(f"o{i}")
            else:
                dim_order.append(str(i + 1))
        for j, m in enumerate(q.metrics):
            md = defn.metrics[m]
            assert isinstance(md.expr, MetricExpr)
            select.append(f"{metric_sql(md.expr.ast, w)} AS {w.quote(f'm{j}')}")
            columns.append(
                ResultColumn(
                    key=f"m{j}",
                    kind="metric",
                    label=md.name,
                    metric=m,
                    data_type=md.data_type,
                    unit=md.unit,
                )
            )
        sql = [
            f"SELECT {', '.join(select + order_cols)}",
            f"FROM (\n{inner}\n) AS d",
        ]

        where: list[str] = []
        for c in [*q.filters, *conditions]:
            f = defn.fields[c.field]
            col = w.quote(f.code)
            if c.op == "range":
                start = _iso(c.values[0] if c.values else None)
                end = _iso(c.values[1] if len(c.values) > 1 else None)
                if start is not None:
                    where.append(f"{col} >= {w.date_param(start)}")
                if end is not None:
                    where.append(f"{col} < {w.date_param(end)}")
                continue
            values = [coerce(f.db_type, v) for v in c.values if v is not None]
            if not values:
                continue
            cond = w.in_values(col, values)
            where.append(cond if c.op == "in" else f"NOT ({cond})")
        if where:
            sql.append("WHERE " + " AND ".join(where))
        if q.dims:
            sql.append("GROUP BY " + ", ".join(str(i + 1) for i in range(len(q.dims))))
        order: list[str] = []
        if q.sort is not None:
            idx = int(q.sort.by[1:])
            target = dim_order[idx] if q.sort.by[0] == "d" else str(len(q.dims) + idx + 1)
            order.append(f"{target} {q.sort.dir.upper()}")
        order += [o for o in dim_order if f"{o} ASC" not in order and f"{o} DESC" not in order]
        if order:
            sql.append("ORDER BY " + ", ".join(order))
        sql.append(f"LIMIT {int(limit) + 1}")
        return Compiled(sql="\n".join(sql), params=w.params, columns=columns, width=len(select))
