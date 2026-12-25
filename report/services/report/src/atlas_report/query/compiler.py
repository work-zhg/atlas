"""SqlCompiler：结构化查询 → SQL（c4-model/report/code-query.html）。

    FROM、列名    只来自数据集定义（都和分析库核对过）
    指标          从语法树生成：除法分子转小数、分母包 NULLIF（分母为 0 得空值，不报错）
    时间分组      按方言（各方言给出同样形状的文本：2026-01、2026-Q1……）
    筛选          值一律作为参数；先按列的类型转好（日期、整数、小数、文本）
    排序          有排序依据的维度（阶段按阶段序号）按 MIN(依据) 排
    条数          LIMIT 条数 + 1：多出来就说明超了，不用另发 COUNT(*)

★ 用户没有写 SQL 的入口；这里也不拼任何用户输入的文字。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from uuid import UUID

from ..connections import ConnectionSpec, Dialect, SqlWriter
from ..datasets import Agg, Bin, Col, DatasetDef, DataType, FieldKind, MetricExpr, Neg, Node, Num
from .model import Condition, ResultColumn, StructuredQuery

__all__ = ["Compiled", "SqlCompiler"]


@dataclass(frozen=True)
class Compiled:
    sql: str
    params: list[Any]
    columns: list[ResultColumn]
    #: 结果里前多少列是要给出去的（后面是排序用的辅助列）
    width: int


def coerce(db_type: str, value: Any) -> Any:
    """筛选值按列的类型转好：参数的类型要和列对得上（PostgreSQL 按列推断参数类型）。"""
    if value is None:
        return None
    t = db_type.lower()
    try:
        if t.startswith(("date", "timestamp")):
            return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])
        if "int" in t:
            return int(value)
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
    """结构化查询 → 一条参数化的 SQL。"""

    @staticmethod
    def metric_sql(node: Node | None, w: SqlWriter) -> str:
        if node is None:
            return "*"
        if isinstance(node, Num):
            return str(int(node.v)) if node.v.is_integer() else repr(node.v)
        if isinstance(node, Col):
            return w.quote(node.code)
        if isinstance(node, Neg):
            return f"(-{SqlCompiler.metric_sql(node.e, w)})"
        if isinstance(node, Bin):
            left, right = SqlCompiler.metric_sql(node.l, w), SqlCompiler.metric_sql(node.r, w)
            if node.op == "/":
                return f"({w.to_float(left)} / NULLIF({right}, 0))"
            return f"({left} {node.op} {right})"
        if isinstance(node, Agg):
            if node.fn == "COUNTD":
                return f"COUNT(DISTINCT {SqlCompiler.metric_sql(node.arg, w)})"
            return f"{node.fn}({SqlCompiler.metric_sql(node.arg, w)})"
        raise TypeError(f"不认识的语法树节点 {node!r}")

    @staticmethod
    def compile(
        defn: DatasetDef,
        q: StructuredQuery,
        conditions: Sequence[Condition],
        dialect: Dialect,
        spec: ConnectionSpec,
        *,
        limit: int,
        extra_metrics: Sequence[tuple[str, MetricExpr]] = (),
    ) -> Compiled:
        """extra_metrics：指标试算时还没保存的表达式（名字, 语法树）。"""
        w = dialect.writer()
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
        metric_exprs: list[tuple[str, UUID | None, DataType, MetricExpr]] = []
        for m in q.metrics:
            md = defn.metrics[m]
            assert isinstance(md.expr, MetricExpr)
            metric_exprs.append((md.name, m, md.data_type, md.expr))
        for name, expr in extra_metrics:
            metric_exprs.append((name, None, DataType.DECIMAL, expr))
        for j, (name, uuid, data_type, expr) in enumerate(metric_exprs):
            select.append(f"{SqlCompiler.metric_sql(expr.ast, w)} AS {w.quote(f'm{j}')}")
            columns.append(
                ResultColumn(
                    key=f"m{j}", kind="metric", label=name, metric=uuid, data_type=data_type
                )
            )
        sql = [
            f"SELECT {', '.join(select + order_cols)}",
            f"FROM {dialect.table_ref(spec, defn.table)}",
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
