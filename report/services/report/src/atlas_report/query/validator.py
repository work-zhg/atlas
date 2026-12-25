"""QueryValidator：拿数据集定义核对一份查询（c4-model/report/code-query.html）。

字段在不在、有没有失效（字段已变），指标在不在（指标已删除）、算不算得出来，维度和时间放对了没有，
粒度合不合法，条数不超过系统上限。失效的直接回原因，不为一张注定画错的图去碰库。
"""

from __future__ import annotations

from ..datasets import DatasetDef, DatasetSource, FieldKind, TimeGrain
from .model import Condition, FailureCode, QueryFailure, StructuredQuery

__all__ = ["QueryValidator"]

MAX_DIMS = 4
MAX_METRICS = 8
_GRAIN_TEXT = {"day": "日", "week": "周", "month": "月", "quarter": "季", "year": "年"}


class QueryValidator:
    """画之前先对一遍定义；第一处不对就回原因。"""

    @staticmethod
    def allowed_grains(defn: DatasetDef, code: str) -> tuple[str, ...]:
        """按月更新的数据集不能按日、周分组；指标库的不能选，一格多宽按时间范围自动定。"""
        if defn.source is DatasetSource.PROMQL:
            return ()
        if code == defn.time_field and defn.time_grain == TimeGrain.MONTH.value:
            return ("month", "quarter", "year")
        return ("day", "week", "month", "quarter", "year")

    @staticmethod
    def check(
        q: StructuredQuery, conditions: list[Condition], defn: DatasetDef, *, row_limit: int
    ) -> None:
        if not q.dims and not q.metrics:
            raise QueryFailure(FailureCode.BAD_QUERY, "还没选维度和指标")
        if len(q.dims) > MAX_DIMS or len(q.metrics) > MAX_METRICS:
            raise QueryFailure(
                FailureCode.BAD_QUERY, f"一张图最多 {MAX_DIMS} 个维度、{MAX_METRICS} 个指标"
            )
        if q.limit > row_limit:
            raise QueryFailure(FailureCode.BAD_QUERY, f"一张图最多取 {row_limit} 行")
        if defn.source is DatasetSource.PROMQL:
            times = sum(d.field == defn.time_field for d in q.dims)
            if times > 1 or (times and not q.metrics):
                raise QueryFailure(FailureCode.BAD_QUERY, "时间要和指标一起用，只能用一次")
        elif q.top is not None:
            raise QueryFailure(FailureCode.BAD_QUERY, "只有指标库的数据集能只看最高的几条")
        used: list[str] = []
        for d in q.dims:
            f = defn.fields.get(d.field)
            if f is None:
                raise QueryFailure(
                    FailureCode.FIELD_CHANGED,
                    f"用到的字段 {d.field} 已从数据集删除",
                    fields=[d.field],
                )
            if f.kind == FieldKind.NUMBER.value:
                raise QueryFailure(
                    FailureCode.BAD_QUERY, f"[{f.label}] 是数值，要经指标使用，不能当维度"
                )
            if f.hidden:
                raise QueryFailure(FailureCode.BAD_QUERY, f"[{f.label}] 是隐藏字段，不能直接出图")
            if (
                f.kind == FieldKind.TIME.value
                and d.grain
                and d.grain not in QueryValidator.allowed_grains(defn, f.code)
            ):
                raise QueryFailure(
                    FailureCode.BAD_QUERY,
                    f"[{f.label}] 不能选粒度：一格多宽按时间范围自动定"
                    if defn.source is DatasetSource.PROMQL
                    else f"[{f.label}] 是按月更新的，不能按{_GRAIN_TEXT[d.grain]}分组",
                )
            used.append(f.code)
            if f.order_by:
                used.append(f.order_by)
        for m in q.metrics:
            md = defn.metrics.get(m)
            if md is None:
                raise QueryFailure(FailureCode.METRIC_DELETED, "用到的指标已删除", metric=str(m))
            if md.expr is None:
                raise QueryFailure(
                    FailureCode.METRIC_BROKEN,
                    f"指标「{md.name}」算不出来：{md.error}",
                    metric=str(m),
                )
            used.extend(md.expr.cols)
        for c in [*q.filters, *conditions]:
            f = defn.fields.get(c.field)
            if f is None:
                raise QueryFailure(
                    FailureCode.FIELD_CHANGED,
                    f"筛选用到的字段 {c.field} 已从数据集删除",
                    fields=[c.field],
                )
            if c.op == "range" and f.kind != FieldKind.TIME.value:
                raise QueryFailure(FailureCode.BAD_QUERY, f"[{f.label}] 不是时间，不能按范围筛")
            used.append(f.code)
        if q.sort is not None:
            kind, idx = q.sort.by[:1], q.sort.by[1:]
            size = len(q.dims) if kind == "d" else len(q.metrics) if kind == "m" else 0
            if not idx.isdigit() or int(idx) >= size:
                raise QueryFailure(FailureCode.BAD_QUERY, f"排序依据 {q.sort.by} 不对")
        lost = sorted({c for c in used if c in defn.missing})
        if lost:
            names = "、".join(f"『{defn.label(c)}』" for c in lost)
            raise QueryFailure(
                FailureCode.FIELD_CHANGED, f"字段已变：{names}在分析库里找不到了", fields=lost
            )
