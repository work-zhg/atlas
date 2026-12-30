from __future__ import annotations

from ..datasets import DatasetDef, DatasetSource, FieldKind, TimeGrain
from ..i18n import t
from .model import Condition, FailureCode, Grain, QueryFailure, StructuredQuery

__all__ = ["QueryValidator"]

MAX_DIMS = 4
MAX_METRICS = 8


class QueryValidator:
    @staticmethod
    def allowed_grains(defn: DatasetDef, code: str) -> tuple[Grain, ...]:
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
            raise QueryFailure(FailureCode.BAD_QUERY, t("query.chooseFields"))
        if len(q.dims) > MAX_DIMS or len(q.metrics) > MAX_METRICS:
            raise QueryFailure(
                FailureCode.BAD_QUERY,
                t(
                    "query.tooMany",
                    dims=MAX_DIMS,
                    metrics=MAX_METRICS,
                ),
            )
        if q.limit > row_limit:
            raise QueryFailure(FailureCode.BAD_QUERY, t("query.tooManyRows", count=row_limit))
        if defn.source is DatasetSource.PROMQL:
            times = sum(d.field == defn.time_field for d in q.dims)
            if times > 1 or (times and not q.metrics):
                raise QueryFailure(FailureCode.BAD_QUERY, t("query.timeAlone"))
        elif q.top is not None:
            raise QueryFailure(FailureCode.BAD_QUERY, t("query.topPromqlOnly"))
        used: list[str] = []
        for d in q.dims:
            f = defn.fields.get(d.field)
            if f is None:
                raise QueryFailure(
                    FailureCode.FIELD_CHANGED,
                    t("query.fieldRemoved", field=d.field),
                    fields=[d.field],
                )
            if f.kind == FieldKind.NUMBER.value:
                raise QueryFailure(FailureCode.BAD_QUERY, t("query.numberAsDim", field=f.label))
            if f.hidden:
                raise QueryFailure(FailureCode.BAD_QUERY, t("query.hiddenField", field=f.label))
            if (
                f.kind == FieldKind.TIME.value
                and d.grain
                and d.grain not in QueryValidator.allowed_grains(defn, f.code)
            ):
                raise QueryFailure(
                    FailureCode.BAD_QUERY,
                    t("query.grainFixed", field=f.label)
                    if defn.source is DatasetSource.PROMQL
                    else t("query.monthOnly", field=f.label),
                )
            used.append(f.code)
            if f.order_by:
                used.append(f.order_by)
        for m in q.metrics:
            md = defn.metrics.get(m)
            if md is None:
                raise QueryFailure(FailureCode.METRIC_DELETED, t("query.metricGone"), metric=str(m))
            if md.expr is None:
                raise QueryFailure(
                    FailureCode.METRIC_BROKEN,
                    t("query.metricBroken", metric=md.name, problem=md.error),
                    metric=str(m),
                )
            used.extend(md.expr.cols)
        for c in [*q.filters, *conditions]:
            f = defn.fields.get(c.field)
            if f is None:
                raise QueryFailure(
                    FailureCode.FIELD_CHANGED,
                    t("query.filterRemoved", field=c.field),
                    fields=[c.field],
                )
            if c.op == "range" and f.kind != FieldKind.TIME.value:
                raise QueryFailure(
                    FailureCode.BAD_QUERY,
                    t("query.notTime", field=f.label),
                )
            used.append(f.code)
        if q.sort is not None:
            kind, idx = q.sort.by[:1], q.sort.by[1:]
            size = len(q.dims) if kind == "d" else len(q.metrics) if kind == "m" else 0
            if not idx.isdigit() or int(idx) >= size:
                raise QueryFailure(FailureCode.BAD_QUERY, t("query.badSort", by=q.sort.by))
        lost = sorted({c for c in used if c in defn.missing})
        if lost:
            gone = t("query.fieldsGone", fields=[defn.label(c) for c in lost])
            raise QueryFailure(FailureCode.FIELD_CHANGED, gone, fields=lost)
