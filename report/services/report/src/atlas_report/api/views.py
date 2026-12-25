"""接口返回的形状：表里的行 → JSON。密码一律不出现。"""

from __future__ import annotations

from typing import Any, TypedDict

from atlas_base import iso

from ..access import Caller, Visibility
from ..connections import KIND_TEXT, Connection, ConnSource, ConnStatus, DbKind, SslMode
from ..dashboards import Chart, Dashboard, FilterKind, Status
from ..datasets import (
    ColumnSnapshot,
    Dataset,
    DatasetDef,
    DatasetSource,
    DataType,
    FieldKind,
    Rollup,
    TimeGrain,
)
from ..datasets.expr import ExprError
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
    source: ConnSource
    host: str | None
    port: int | None
    database: str | None
    schema: str | None
    ssl_mode: SslMode
    account: str | None
    timeout_s: int
    max_concurrent: int
    server_version: str | None
    writable: bool | None
    status: ConnStatus
    status_reason: str | None
    checked_at: str | None
    created_by: str
    created_at: str
    version: int
    datasets: int | None


def connection_view(c: Connection, datasets: int | None = None) -> ConnectionOut:
    """平台提供的：地址、端口、库、账号都不给（一律 null），企业只用它看表、建数据集。"""
    hidden = c.provided
    return {
        "conn_uuid": str(c.conn_uuid),
        "name": c.name,
        "description": c.description,
        "kind": DbKind(c.kind),
        "kind_text": KIND_TEXT[DbKind(c.kind)],
        "source": ConnSource(c.source),
        "host": None if hidden else c.host,
        "port": None if hidden else c.port,
        "database": None if hidden else c.database_name,
        "schema": c.schema_name,
        "ssl_mode": SslMode(c.ssl_mode),
        "account": None if hidden else c.account,
        "timeout_s": c.timeout_s,
        "max_concurrent": c.max_concurrent,
        "server_version": c.server_version,
        "writable": c.writable,
        "status": ConnStatus(c.status),
        "status_reason": c.status_reason,
        "checked_at": iso(c.checked_at),
        "created_by": c.created_by,
        "created_at": iso(c.created_at),
        "version": c.row_version,
        "datasets": datasets,
    }


class DatasetHead(TypedDict):
    """列表和详情都有的几项。"""

    dataset_uuid: str
    name: str
    description: str | None
    conn_uuid: str
    conn_name: str | None
    source: DatasetSource
    #: 指标库的没有表：空串
    table: str
    #: 系统预置的：不能改、不能删
    preset: bool
    visibility: Visibility
    readable: bool
    drifted: bool
    created_by: str
    owner_name: str | None
    updated_at: str
    version: int


class DatasetBriefOut(DatasetHead):
    #: 各有几个
    fields: int
    metrics: int


def _dataset_head(
    d: Dataset, caller: Caller, conn_name: str | None, owner_name: str | None
) -> DatasetHead:
    return {
        "dataset_uuid": str(d.dataset_uuid),
        "name": d.name,
        "description": d.description,
        "conn_uuid": str(d.conn_uuid),
        "conn_name": conn_name,
        "source": DatasetSource(d.source),
        "table": d.table_name,
        "preset": d.preset is not None,
        "visibility": Visibility(d.visibility),
        "readable": caller.readable(d.ref()),
        "drifted": bool(d.schema_missing),
        "created_by": d.created_by,
        "owner_name": owner_name,
        "updated_at": iso(d.updated_at),
        "version": d.row_version,
    }


def dataset_brief(
    d: Dataset, caller: Caller, *, conn_name: str | None = None, owner_name: str | None = None
) -> DatasetBriefOut:
    return {
        **_dataset_head(d, caller, conn_name, owner_name),
        "fields": len(d.fields),
        "metrics": len(d.metrics),
    }


class DatasetMetric(TypedDict):
    metric_uuid: str
    name: str
    data_type: DataType
    #: 用字段编码写的表达式，和给人看的（字段换成显示名）
    expr: str
    display: str
    #: 只有 PromQL 的有
    rollup: Rollup | None
    description: str | None
    cols: list[str]
    error: str | None
    warnings: list[str]


class DatasetFieldOut(TypedDict):
    code: str
    label: str
    kind: FieldKind
    hidden: bool
    order_by: str | None
    db_type: str
    missing: bool


class TableDrift(TypedDict):
    missing: list[str]
    added: list[str]
    ignored: list[str]
    checked_at: str | None
    snapshot: list[ColumnSnapshot]


class DatasetOut(DatasetHead):
    time_field: str | None
    time_grain: TimeGrain | None
    fields: list[DatasetFieldOut]
    metrics: list[DatasetMetric]
    schema: TableDrift


def dataset_view(
    d: Dataset, caller: Caller, *, conn_name: str | None = None, owner_name: str | None = None
) -> DatasetOut:
    labels = {f.code: f.label for f in d.fields}
    metrics: list[DatasetMetric] = []
    for m in d.metrics:
        try:
            expr = m.expr(d.fields)
            display, error, cols, warnings = (
                expr.display(labels),
                None,
                list(expr.cols),
                list(expr.warnings),
            )
        except ExprError as exc:
            display, error, cols, warnings = m.expr_text, exc.message, [], []
        metrics.append(
            {
                "metric_uuid": str(m.metric_uuid),
                "name": m.name,
                "data_type": DataType(m.data_type),
                "expr": m.expr_text,
                "display": display,
                "rollup": Rollup(m.rollup) if m.rollup else None,
                "description": m.description,
                "cols": cols,
                "error": error,
                "warnings": warnings,
            }
        )
    return {
        **_dataset_head(d, caller, conn_name, owner_name),
        "time_field": d.time_field,
        "time_grain": TimeGrain(d.time_grain) if d.time_grain else None,
        "fields": [
            {
                "code": f.code,
                "label": f.label,
                "kind": FieldKind(f.kind),
                "hidden": f.hidden,
                "order_by": f.order_by,
                "db_type": f.db_type,
                "missing": f.code in (d.schema_missing or []),
            }
            for f in d.fields
        ],
        "metrics": metrics,
        "schema": {
            "missing": list(d.schema_missing or []),
            "added": list(d.schema_added or []),
            "ignored": list(d.schema_ignored or []),
            "checked_at": iso(d.schema_checked_at),
            "snapshot": list(d.schema_snapshot or []),
        },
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
    description: str | None
    display: str | None
    cols: list[str]
    error: str | None


class DefinitionOut(TypedDict):
    dataset_uuid: str
    name: str
    source: DatasetSource
    visibility: Visibility
    readable: bool
    time_field: str | None
    time_grain: TimeGrain | None
    missing: list[str]
    fields: list[DefinitionField]
    metrics: list[DefinitionMetric]


def definition_view(defn: DatasetDef, readable: bool) -> DefinitionOut:
    """看板、编辑器用的数据集定义（不含表结构快照）。"""
    return {
        "dataset_uuid": str(defn.dataset_uuid),
        "name": defn.name,
        "source": defn.source,
        "visibility": defn.visibility,
        "readable": readable,
        "time_field": defn.time_field,
        "time_grain": defn.time_grain,
        "missing": sorted(defn.missing),
        "fields": [
            {"code": f.code, "label": f.label, "kind": f.kind, "hidden": f.hidden}
            for f in defn.fields.values()
        ],
        "metrics": [
            {
                "metric_uuid": str(m.metric_uuid),
                "name": m.name,
                "data_type": m.data_type,
                "description": m.description,
                "display": m.expr.display({c: f.label for c, f in defn.fields.items()})
                if m.expr
                else None,
                "cols": list(m.expr.cols) if m.expr else [],
                "error": m.error,
            }
            for m in defn.metrics.values()
        ],
    }


class ChartOut(TypedDict):
    chart_uuid: str
    title: str
    query: StructuredQuery
    #: 形式、显示选项、指标的名字和格式：前端定、前端用，这里原样存取（card_style、看板的 style 同）
    view: dict[str, Any]
    width: int
    height: int
    card_style: dict[str, Any] | None
    position: int


def chart_view(c: Chart) -> ChartOut:
    return {
        "chart_uuid": str(c.chart_uuid),
        "title": c.title,
        "query": StructuredQuery.model_validate(c.query),
        "view": c.view,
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
    status: Status
    owner_uid: str
    owner_name: str
    mine: bool
    editable: bool
    #: 系统预置的：谁都不能改，可以复制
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
    """charts：列表不取图表本身，把数好的张数传进来。"""
    return {
        "dashboard_uuid": str(d.dashboard_uuid),
        "name": d.name,
        "description": d.description,
        "group": d.group_name,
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
    #: 图 → 它的哪个字段受这个筛选器影响（空：不受影响）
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
    """打开一个看板要的全部内容：图表、筛选器、样式，和图上用到的数据集定义。"""
    return {
        **dashboard_view(d, caller, starred=starred, owner_name=owner_name),
        "style": d.style or {},
        "charts": [chart_view(c) for c in d.charts],
        "filters": [
            {
                "filter_uuid": str(f.filter_uuid),
                "kind": FilterKind(f.kind),
                "title": f.title,
                "field_code": f.field_code,
                "props": f.props or {},
                "links": f.links or {},
            }
            for f in d.filters
        ],
        "datasets": datasets,
    }
