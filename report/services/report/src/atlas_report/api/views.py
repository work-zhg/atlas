from __future__ import annotations

from typing import Any, TypedDict

from atlas_base import iso

from ..access import Caller, Visibility
from ..connections import KIND_TEXT, Connection, ConnStatus, DbKind, SslMode
from ..dashboards import Chart, Dashboard, FilterKind, Status
from ..datasets import (
    Dataset,
    DatasetDef,
    DataType,
    FieldKind,
    Language,
    Locked,
    Origin,
    Rollup,
    TimeGrain,
)
from ..i18n import t
from ..naming import PRESETS
from ..query import StructuredQuery

__all__ = [
    "chart_view",
    "connection_view",
    "dashboard_detail",
    "dashboard_view",
    "dataset_brief",
    "dataset_view",
    "definition_view",
]


class ConnectionOut(TypedDict):
    conn_uuid: str
    name: str
    description: str | None
    kind: DbKind
    kind_text: str
    host: str
    port: int
    database: str
    schema: str | None
    ssl_mode: SslMode
    account: str
    timeout_s: int
    max_concurrent: int
    server_version: str | None
    writable: bool | None
    status: ConnStatus
    status_reason: str | None
    checked_at: str | None
    created_by: str
    created_at: str
    updated_at: str
    version: int
    datasets: int | None


def connection_view(c: Connection, datasets: int | None = None) -> ConnectionOut:
    return {
        "conn_uuid": str(c.conn_uuid),
        "name": c.shown,
        "description": c.about,
        "kind": DbKind(c.kind),
        "kind_text": KIND_TEXT[DbKind(c.kind)],
        "host": c.host,
        "port": c.port,
        "database": c.database_name,
        "schema": c.schema_name,
        "ssl_mode": SslMode(c.ssl_mode),
        "account": c.account,
        "timeout_s": c.timeout_s,
        "max_concurrent": c.max_concurrent,
        "server_version": c.server_version,
        "writable": c.writable,
        "status": ConnStatus(c.status),
        "status_reason": c.problem,
        "checked_at": iso(c.checked_at),
        "created_by": c.created_by,
        "created_at": iso(c.created_at),
        "updated_at": iso(c.updated_at),
        "version": c.row_version,
        "datasets": datasets,
    }


class DatasetHead(TypedDict):
    """origin 是数据从哪来，source_names 是用到的数据视图的名称，或那个数据源的名称。

    locked 是不能编辑的原因，空就是能编辑。owned 是我能给别人授权。
    """

    dataset_uuid: str
    name: str
    description: str | None
    origin: Origin
    promql: bool
    conn_uuid: str | None
    source_names: list[str]
    preset: bool
    visibility: Visibility
    readable: bool
    owned: bool
    locked: str | None
    removable: bool
    created_by: str
    owner_name: str
    updated_at: str
    version: int


class DatasetBriefOut(DatasetHead):
    fields: int
    metrics: int


def _dataset_head(
    d: Dataset, caller: Caller, source_names: list[str], owner_name: str, locked: Locked | None
) -> DatasetHead:
    ref = d.ref()
    own = d.origin == Origin.OWN.value
    return {
        "dataset_uuid": str(d.dataset_uuid),
        "name": d.shown,
        "description": PRESETS.shown(d.description, d.preset),
        "origin": Origin(d.origin),
        "promql": d.from_promql,
        "conn_uuid": str(d.conn_uuid) if own and d.conn_uuid else None,
        "source_names": source_names,
        "preset": d.preset is not None,
        "visibility": ref.visibility,
        "readable": caller.readable(ref),
        "owned": caller.snapshot.owns(ref),
        "locked": locked.message if locked is not None else None,
        "removable": caller.manager and d.preset is None and caller.readable(ref),
        "created_by": d.created_by,
        "owner_name": t("dataset.system") if d.preset is not None else owner_name,
        "updated_at": iso(d.updated_at),
        "version": d.row_version,
    }


def dataset_brief(
    d: Dataset, caller: Caller, source_names: list[str], owner_name: str, locked: Locked | None
) -> DatasetBriefOut:
    return {
        **_dataset_head(d, caller, source_names, owner_name, locked),
        "fields": len(d.fields),
        "metrics": len(d.metrics),
    }


class DatasetMetric(TypedDict):
    metric_uuid: str
    name: str
    data_type: DataType
    expr: str
    unit: str
    rollup: Rollup | None
    description: str | None
    error: str | None


class DatasetFieldOut(TypedDict):
    code: str
    label: str
    kind: FieldKind
    db_type: str
    hidden: bool


class DatasetOut(DatasetHead):
    """query 是数据集的 SQL，PromQL 的为空。charts 是有几张图表在用。"""

    query: str
    time_field: str | None
    time_grain: TimeGrain | None
    fields: list[DatasetFieldOut]
    metrics: list[DatasetMetric]
    charts: int


def dataset_view(
    d: Dataset,
    caller: Caller,
    source_names: list[str],
    owner_name: str,
    locked: Locked | None,
    *,
    charts: int,
) -> DatasetOut:
    defn = DatasetDef.of(d)
    return {
        **_dataset_head(d, caller, source_names, owner_name, locked),
        "query": defn.sql,
        "time_field": defn.time_field,
        "time_grain": defn.time_grain,
        "fields": [
            {
                "code": f.code,
                "label": f.label,
                "kind": f.kind,
                "db_type": f.db_type,
                "hidden": f.hidden,
            }
            for f in defn.fields.values()
        ],
        "metrics": [
            {
                "metric_uuid": str(m.metric_uuid),
                "name": defn.metrics[m.metric_uuid].name,
                "data_type": DataType(m.data_type),
                "expr": m.expr_text,
                "unit": m.unit,
                "rollup": Rollup(m.rollup) if m.rollup else None,
                "description": defn.metrics[m.metric_uuid].description,
                "error": defn.metrics[m.metric_uuid].error,
            }
            for m in d.metrics
        ],
        "charts": charts,
    }


class DefinitionField(TypedDict):
    code: str
    label: str
    kind: FieldKind
    hidden: bool


class DefinitionMetric(TypedDict):
    metric_uuid: str
    name: str
    data_type: DataType
    unit: str
    description: str | None
    display: str | None
    error: str | None


class DefinitionOut(TypedDict):
    dataset_uuid: str
    name: str
    origin: Origin
    promql: bool
    visibility: Visibility
    readable: bool
    time_field: str | None
    time_grain: TimeGrain | None
    fields: list[DefinitionField]
    metrics: list[DefinitionMetric]


def definition_view(defn: DatasetDef, readable: bool) -> DefinitionOut:
    labels = {c: f.label for c, f in defn.fields.items()}
    return {
        "dataset_uuid": str(defn.dataset_uuid),
        "name": defn.name,
        "origin": defn.origin,
        "promql": defn.lang is Language.PROMQL,
        "visibility": defn.visibility,
        "readable": readable,
        "time_field": defn.time_field,
        "time_grain": defn.time_grain,
        "fields": [
            {"code": f.code, "label": f.label, "kind": f.kind, "hidden": f.hidden}
            for f in defn.fields.values()
        ],
        "metrics": [
            {
                "metric_uuid": str(m.metric_uuid),
                "name": m.name,
                "data_type": m.data_type,
                "unit": m.unit,
                "description": m.description,
                "display": m.expr.display(labels) if m.expr else None,
                "error": m.error,
            }
            for m in defn.metrics.values()
        ],
    }


class ChartOut(TypedDict):
    chart_uuid: str
    title: str
    query: StructuredQuery
    view: dict[str, Any]
    width: int
    height: int
    card_style: dict[str, Any] | None
    position: int


def chart_view(c: Chart, preset: str | None = None) -> ChartOut:
    return {
        "chart_uuid": str(c.chart_uuid),
        "title": PRESETS.shown(c.title, preset),
        "query": StructuredQuery.model_validate(c.query),
        "view": PRESETS.shown_in(c.view, preset),
        "width": c.width,
        "height": c.height,
        "card_style": c.card_style,
        "position": c.position,
    }


class DashboardBriefOut(TypedDict):
    dashboard_uuid: str
    name: str
    description: str | None
    group: str | None
    group_title: str | None
    status: Status
    owner_uid: str
    owner_name: str
    mine: bool
    editable: bool
    preset: bool
    starred: bool
    charts_count: int
    updated_at: str
    published_at: str | None
    version: int


def dashboard_view(
    d: Dashboard,
    caller: Caller,
    *,
    charts: int | None = None,
    starred: bool = False,
    owner_name: str | None = None,
) -> DashboardBriefOut:
    return {
        "dashboard_uuid": str(d.dashboard_uuid),
        "name": d.shown,
        "description": PRESETS.shown(d.description, d.preset),
        "group": d.group_name,
        "group_title": PRESETS.shown(d.group_name, d.preset),
        "status": Status(d.status),
        "owner_uid": d.owner_uid,
        "owner_name": owner_name or d.owner_uid,
        "mine": d.owner_uid == caller.operator_uid,
        "editable": d.editable_by(caller),
        "preset": d.preset is not None,
        "starred": starred,
        "charts_count": len(d.charts) if charts is None else charts,
        "updated_at": iso(d.updated_at),
        "published_at": iso(d.published_at),
        "version": d.row_version,
    }


class BoardFilterOut(TypedDict):
    filter_uuid: str
    kind: FilterKind
    title: str
    field_code: str | None
    props: dict[str, Any]
    links: dict[str, str | None]


class DashboardOut(DashboardBriefOut):
    style: dict[str, Any]
    charts: list[ChartOut]
    filters: list[BoardFilterOut]
    datasets: dict[str, DefinitionOut]


def dashboard_detail(
    d: Dashboard,
    caller: Caller,
    *,
    datasets: dict[str, DefinitionOut],
    starred: bool = False,
    owner_name: str | None = None,
) -> DashboardOut:
    return {
        **dashboard_view(d, caller, starred=starred, owner_name=owner_name),
        "style": d.style or {},
        "charts": [chart_view(c, d.preset) for c in d.charts],
        "filters": [
            {
                "filter_uuid": str(f.filter_uuid),
                "kind": FilterKind(f.kind),
                "title": PRESETS.shown(f.title, d.preset),
                "field_code": f.field_code,
                "props": f.props or {},
                "links": f.links or {},
            }
            for f in d.filters
        ],
        "datasets": datasets,
    }
