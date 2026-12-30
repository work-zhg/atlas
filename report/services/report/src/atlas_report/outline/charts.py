from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from atlas_base import listed

from ..dashboards import Chart, ChartDoc
from ..datasets import DatasetDef, DatasetSource, FieldDef, FieldKind, TimeGrain
from ..errors import Invalid
from ..i18n import t
from ..query import Condition, DimRef, Grain, QueryFailure, QueryValidator, Sort, StructuredQuery
from .names import Names, Vocabulary, picked
from .shapes import ROWS, ChartEditIn, ChartNew, SortIn, Subject, WhereIn, Width
from .values import Values

__all__ = ["SHAPES", "ChartWriter", "Shape", "chart_doc", "chart_problem", "width_of"]

_SPAN: dict[Width, int] = {"full": 12, "two_thirds": 8, "half": 6, "third": 4, "quarter": 3}
_RANKED = frozenset({"Bar", "Pie"})
_SERIES = frozenset({"Line", "Area", "Column"})
_STACKED = frozenset({"Area", "Column"})
_ONLY: dict[str, frozenset[str]] = {
    "compare": frozenset({"Kpi"}),
    "spark": frozenset({"Kpi"}),
    "upBad": frozenset({"Kpi"}),
    "stack": _STACKED,
    "refs": frozenset({"Line"}),
}
_SAID = {"compare": "compare", "spark": "spark", "upBad": "up_is_bad", "stack": "stack"}
_HEIGHT, _KPI_HEIGHT = 270, 110


@dataclass(frozen=True)
class Shape:
    dims: tuple[int, int]
    metrics: tuple[int, int]

    def takes(self, dims: int, metrics: int) -> bool:
        return (
            self.dims[0] <= dims <= self.dims[1] and self.metrics[0] <= metrics <= self.metrics[1]
        )


SHAPES: dict[str, Shape] = {
    "Line": Shape((1, 2), (1, 4)),
    "Area": Shape((1, 2), (1, 4)),
    "Column": Shape((1, 2), (1, 4)),
    "Bar": Shape((1, 1), (1, 1)),
    "Pie": Shape((1, 1), (1, 1)),
    "Scatter": Shape((1, 1), (2, 2)),
    "DualAxes": Shape((1, 1), (2, 2)),
    "Funnel": Shape((1, 1), (1, 1)),
    "Radar": Shape((1, 2), (1, 1)),
    "Heatmap": Shape((2, 2), (1, 1)),
    "Kpi": Shape((0, 0), (1, 1)),
    "Table": Shape((0, 3), (1, 6)),
}


def width_of(span: int) -> Width | int:
    return next((width for width, cells in _SPAN.items() if cells == span), span)


def span_of(width: Width | None, chart_type: str) -> int:
    return _SPAN[width or ("quarter" if chart_type == "Kpi" else "half")]


def chart_doc(chart: Chart) -> ChartDoc:
    return ChartDoc(
        chart_uuid=chart.chart_uuid,
        title=chart.title,
        query=StructuredQuery.model_validate(chart.query),
        view=dict(chart.view),
        width=chart.width,
        height=chart.height,
        card_style=chart.card_style,
    )


def chart_problem(
    defn: DatasetDef | None,
    chart_type: str,
    q: StructuredQuery,
    conditions: list[Condition],
    row_limit: int,
) -> str | None:
    if defn is None:
        return t("dataset.deleted")
    dims, metrics, shape = len(q.dims), len(q.metrics), SHAPES[chart_type]
    if not shape.takes(dims, metrics):
        return t(
            "outline.badShape",
            type=chart_type,
            dims=_count(shape.dims),
            metrics=_count(shape.metrics),
            hasDims=dims,
            hasMetrics=metrics,
        )
    if chart_type in _SERIES and dims > 1 and metrics > 1:
        return t("outline.oneMetricPerSeries")
    try:
        QueryValidator.check(q, conditions, defn, row_limit=row_limit)
    except QueryFailure as exc:
        return exc.message
    return None


def _count(allowed: tuple[int, int]) -> str:
    low, high = allowed
    return str(low) if low == high else f"{low}–{high}"


class ChartWriter:
    def __init__(self, names: Names, values: Values, row_limit: int) -> None:
        self._names = names
        self._values = values
        self._row_limit = row_limit

    async def subject(self, c: Subject) -> tuple[Vocabulary, StructuredQuery]:
        v = await self._names.dataset(c.dataset)
        dims = _dims(v, c.dims, c.grain, {})
        metrics = [v.metric(m).metric_uuid for m in c.metrics]
        sort = _sort(v, c.sort, dims, metrics)
        if sort is None and c.type in _RANKED and dims and not _is_time(v, dims[0]):
            sort = Sort(by="m0", dir="desc")
        return v, StructuredQuery(
            dataset=v.defn.dataset_uuid,
            dims=dims,
            metrics=metrics,
            filters=await self._where(v, c.where),
            sort=sort,
            limit=c.limit or min(ROWS, self._row_limit),
            top=c.top,
        )

    async def new(self, c: ChartNew) -> ChartDoc:
        v, query = await self.subject(c)
        options: dict[str, Any] = {}
        if c.compare is not None:
            options["compare"] = c.compare.value
        if c.up_is_bad:
            options["upBad"] = True
        if c.spark:
            options["spark"] = True
        if c.stack:
            options["stack"] = True
        doc = ChartDoc(
            title=c.title,
            query=query,
            view={"type": c.type, "options": _fitting(c.type, options, c.title)},
            width=span_of(c.width, c.type),
            height=_KPI_HEIGHT if c.type == "Kpi" else _HEIGHT,
        )
        return self.checked(v, doc)

    async def edit(self, doc: ChartDoc, e: ChartEditIn) -> ChartDoc:
        changes: dict[str, Any] = {}
        if e.new_title is not None:
            changes["title"] = e.new_title
        if e.width is not None:
            changes["width"] = span_of(e.width, doc.view["type"])
        if e.looks_only:
            return doc.model_copy(update=changes)
        q, chart_type = doc.query, e.type or doc.view["type"]
        held = (await self._names.vocabularies([q.dataset])).get(q.dataset)
        v = await self._names.dataset(e.dataset) if e.dataset is not None else held
        if v is None:
            raise Invalid(
                "OUTLINE_BAD_CHART",
                t("outline.inChart", chart=doc.title, problem=t("dataset.deleted")),
            )
        moved = v.defn.dataset_uuid != q.dataset
        if moved and (e.metrics is None or (e.dims is None and q.dims)):
            raise Invalid("OUTLINE_UNCLEAR", t("outline.moveNeedsAll", chart=doc.title))
        grains = {} if moved else {d.field: d.grain for d in q.dims}
        dims = (
            _dims(v, e.dims, e.grain, grains)
            if e.dims is not None
            else [_regrained(v, d, e.grain) for d in q.dims]
        )
        metrics = q.metrics if e.metrics is None else [v.metric(m).metric_uuid for m in e.metrics]
        kept = [] if moved else q.filters
        if e.where is not None or "where" in e.clear:
            kept = [c for c in kept if c.op == "range"]
        query = StructuredQuery(
            dataset=v.defn.dataset_uuid,
            dims=dims,
            metrics=metrics,
            filters=[*kept, *await self._where(v, e.where or [])],
            sort=_resorted(v, q, e, dims, metrics, moved=moved),
            limit=e.limit or (min(ROWS, self._row_limit) if "limit" in e.clear else q.limit),
            top=e.top or (None if "top" in e.clear or moved else q.top),
        )
        view: dict[str, Any] = {
            **doc.view,
            "type": chart_type,
            "options": _options(doc, chart_type, e),
        }
        if "metric_props" in view:
            kept_metrics = {str(m) for m in metrics}
            view["metric_props"] = {
                k: x for k, x in view["metric_props"].items() if k in kept_metrics
            }
        return self.checked(v, doc.model_copy(update={**changes, "query": query, "view": view}))

    def checked(self, v: Vocabulary, doc: ChartDoc) -> ChartDoc:
        problem = chart_problem(v.defn, doc.view["type"], doc.query, [], self._row_limit)
        if problem is not None:
            raise Invalid(
                "OUTLINE_BAD_CHART", t("outline.inChart", chart=doc.title, problem=problem)
            )
        return doc

    async def _where(self, v: Vocabulary, given: Iterable[WhereIn]) -> list[Condition]:
        out = []
        # 逐个：每个条件是对不同字段的一条查询，用来核对写的值真的有
        for w in given:
            f = v.dim(w.field)
            values = await self._values.named(v, f, w.values)
            out.append(Condition(field=f.code, op="not_in" if w.exclude else "in", values=values))
        return out


def _is_time(v: Vocabulary, d: DimRef) -> bool:
    f = v.defn.fields.get(d.field)
    return f is not None and f.kind is FieldKind.TIME


def _grain(v: Vocabulary, f: FieldDef, given: Grain | None, held: Grain | None) -> Grain | None:
    if f.kind is not FieldKind.TIME:
        return None
    if given or held:
        return given or held
    if v.defn.source is DatasetSource.PROMQL:
        return None
    return "day" if v.defn.time_grain is TimeGrain.DAY else "month"


def _dims(
    v: Vocabulary, said: Sequence[str], grain: Grain | None, held: dict[str, Grain | None]
) -> list[DimRef]:
    fields = [v.field(x) for x in dict.fromkeys(said)]
    if grain is not None and all(f.kind is not FieldKind.TIME for f in fields):
        raise Invalid("OUTLINE_UNCLEAR", t("outline.grainNeedsTime"))
    return [DimRef(field=f.code, grain=_grain(v, f, grain, held.get(f.code))) for f in fields]


def _regrained(v: Vocabulary, d: DimRef, grain: Grain | None) -> DimRef:
    return d.model_copy(update={"grain": grain}) if grain and _is_time(v, d) else d


def _sort(
    v: Vocabulary, given: SortIn | None, dims: Sequence[DimRef], metrics: Sequence[UUID]
) -> Sort | None:
    if given is None:
        return None
    in_chart: list[tuple[str, tuple[str, ...]]] = [
        *((f"m{i}", (v.metric_name(m),)) for i, m in enumerate(metrics)),
        *((f"d{i}", (d.field, v.shown(d.field))) for i, d in enumerate(dims)),
    ]
    hits = picked(given.by, in_chart)
    if len(hits) != 1:
        raise Invalid("OUTLINE_UNCLEAR", t("outline.sortNotInChart", by=given.by))
    return Sort(by=hits[0], dir="desc" if given.desc else "asc")


def _resorted(
    v: Vocabulary,
    q: StructuredQuery,
    e: ChartEditIn,
    dims: Sequence[DimRef],
    metrics: Sequence[UUID],
    *,
    moved: bool,
) -> Sort | None:
    if e.sort is not None:
        return _sort(v, e.sort, dims, metrics)
    if q.sort is None or moved or "sort" in e.clear:
        return None
    kind, at = q.sort.by[0], int(q.sort.by[1:])
    was, now = ([d.field for d in x] for x in (q.dims, dims))
    if kind == "m":
        was, now = ([str(m) for m in x] for x in (q.metrics, metrics))
    return Sort(by=f"{kind}{now.index(was[at])}", dir=q.sort.dir) if was[at] in now else None


def _options(doc: ChartDoc, chart_type: str, e: ChartEditIn) -> dict[str, Any]:
    held = dict(doc.view.get("options") or {})
    if chart_type != doc.view["type"]:
        held = {k: x for k, x in held.items() if chart_type in _ONLY.get(k, {chart_type})}
    if "compare" in e.clear:
        held.pop("compare", None)
    given = {
        "compare": e.compare.value if e.compare else None,
        "upBad": e.up_is_bad,
        "spark": e.spark,
        "stack": e.stack,
    }
    wanted = {k: x for k, x in given.items() if x is not None}
    return held | _fitting(chart_type, wanted, doc.title)


def _fitting(chart_type: str, options: dict[str, Any], title: str) -> dict[str, Any]:
    for name, given in options.items():
        if given and chart_type not in _ONLY[name]:
            problem = t("outline.onlyFor", option=_SAID[name], types=listed(sorted(_ONLY[name])))
            raise Invalid("OUTLINE_BAD_CHART", t("outline.inChart", chart=title, problem=problem))
    return options
