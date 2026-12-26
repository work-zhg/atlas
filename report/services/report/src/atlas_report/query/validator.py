from __future__ import annotations

from ..datasets import DatasetDef, DatasetSource, FieldKind, TimeGrain
from .model import Condition, FailureCode, QueryFailure, StructuredQuery

__all__ = ["QueryValidator"]

MAX_DIMS = 4
MAX_METRICS = 8
_GRAIN_TEXT = {"day": "日", "week": "周", "month": "月", "quarter": "季", "year": "年"}


class QueryValidator:
    @staticmethod
    def allowed_grains(defn: DatasetDef, code: str) -> tuple[str, ...]:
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
            raise QueryFailure(FailureCode.BAD_QUERY, "请选择维度和指标")
        if len(q.dims) > MAX_DIMS or len(q.metrics) > MAX_METRICS:
            raise QueryFailure(
                FailureCode.BAD_QUERY, f"单个图表最多 {MAX_DIMS} 个维度、{MAX_METRICS} 个指标"
            )
        if q.limit > row_limit:
            raise QueryFailure(FailureCode.BAD_QUERY, f"单个图表最多查询 {row_limit} 行")
        if defn.source is DatasetSource.PROMQL:
            times = sum(d.field == defn.time_field for d in q.dims)
            if times > 1 or (times and not q.metrics):
                raise QueryFailure(
                    FailureCode.BAD_QUERY, "时间维度需与指标一起使用，且只能使用一次"
                )
        elif q.top is not None:
            raise QueryFailure(FailureCode.BAD_QUERY, "仅 PromQL 数据集支持只显示前几项")
        used: list[str] = []
        for d in q.dims:
            f = defn.fields.get(d.field)
            if f is None:
                raise QueryFailure(
                    FailureCode.FIELD_CHANGED,
                    f"字段 {d.field} 已从数据集删除",
                    fields=[d.field],
                )
            if f.kind == FieldKind.NUMBER.value:
                raise QueryFailure(FailureCode.BAD_QUERY, f"[{f.label}] 为数值字段，不能作为维度")
            if f.hidden:
                raise QueryFailure(FailureCode.BAD_QUERY, f"[{f.label}] 为隐藏字段，不能用于图表")
            if (
                f.kind == FieldKind.TIME.value
                and d.grain
                and d.grain not in QueryValidator.allowed_grains(defn, f.code)
            ):
                raise QueryFailure(
                    FailureCode.BAD_QUERY,
                    f"[{f.label}] 的粒度由时间范围自动确定，不能指定"
                    if defn.source is DatasetSource.PROMQL
                    else f"[{f.label}] 的粒度为月，不能按{_GRAIN_TEXT[d.grain]}分组",
                )
            used.append(f.code)
            if f.order_by:
                used.append(f.order_by)
        for m in q.metrics:
            md = defn.metrics.get(m)
            if md is None:
                raise QueryFailure(FailureCode.METRIC_DELETED, "指标已被删除", metric=str(m))
            if md.expr is None:
                raise QueryFailure(
                    FailureCode.METRIC_BROKEN,
                    f"指标「{md.name}」计算失败：{md.error}",
                    metric=str(m),
                )
            used.extend(md.expr.cols)
        for c in [*q.filters, *conditions]:
            f = defn.fields.get(c.field)
            if f is None:
                raise QueryFailure(
                    FailureCode.FIELD_CHANGED,
                    f"筛选字段 {c.field} 已从数据集删除",
                    fields=[c.field],
                )
            if c.op == "range" and f.kind != FieldKind.TIME.value:
                raise QueryFailure(
                    FailureCode.BAD_QUERY, f"[{f.label}] 不是时间字段，不能按范围筛选"
                )
            used.append(f.code)
        if q.sort is not None:
            kind, idx = q.sort.by[:1], q.sort.by[1:]
            size = len(q.dims) if kind == "d" else len(q.metrics) if kind == "m" else 0
            if not idx.isdigit() or int(idx) >= size:
                raise QueryFailure(FailureCode.BAD_QUERY, f"排序依据 {q.sort.by} 无效")
        lost = sorted({c for c in used if c in defn.missing})
        if lost:
            names = "、".join(f"『{defn.label(c)}』" for c in lost)
            raise QueryFailure(FailureCode.FIELD_CHANGED, f"{names}已不存在", fields=lost)
