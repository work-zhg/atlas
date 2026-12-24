"""接口返回的形状：表里的行 → JSON。密码一律不出现。"""

from __future__ import annotations

from typing import Any, TypedDict

from ..access import Caller
from ..connections import KIND_TEXT, Connection, DbKind
from ..dashboards import Chart, Dashboard
from ..datasets import Dataset, DatasetDef
from ..datasets.expr import ExprError

__all__ = [
    "chart_view",
    "connection_view",
    "dashboard_detail",
    "dashboard_view",
    "dataset_brief",
    "dataset_view",
    "definition_view",
]


def _iso(v: Any) -> str | None:
    return v.isoformat() if v is not None else None


class ConnectionOut(TypedDict):
    conn_uuid: str
    name: str
    description: str | None
    kind: str
    kind_text: str
    source: str
    host: str | None
    port: int | None
    database: str | None
    schema: str | None
    ssl_mode: str
    account: str | None
    timeout_s: int
    max_concurrent: int
    server_version: str | None
    writable: bool | None
    status: str
    status_reason: str | None
    checked_at: str | None
    created_by: str
    created_at: str | None
    version: int
    datasets: int | None


def connection_view(c: Connection, datasets: int | None = None) -> ConnectionOut:
    """平台提供的：地址、端口、库、账号都不给（一律 null），企业只用它看表、建数据集。"""
    hidden = c.provided
    return {
        "conn_uuid": str(c.conn_uuid),
        "name": c.name,
        "description": c.description,
        "kind": c.kind,
        "kind_text": KIND_TEXT.get(DbKind(c.kind), c.kind),
        "source": c.source,
        "host": None if hidden else c.host,
        "port": None if hidden else c.port,
        "database": None if hidden else c.database_name,
        "schema": c.schema_name,
        "ssl_mode": c.ssl_mode,
        "account": None if hidden else c.account,
        "timeout_s": c.timeout_s,
        "max_concurrent": c.max_concurrent,
        "server_version": c.server_version,
        "writable": c.writable,
        "status": c.status,
        "status_reason": c.status_reason,
        "checked_at": _iso(c.checked_at),
        "created_by": c.created_by,
        "created_at": _iso(c.created_at),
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
    table: str
    visibility: str
    readable: bool
    drifted: bool
    created_by: str
    owner_name: str | None
    updated_at: str | None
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
        "table": d.table_name,
        "visibility": d.visibility,
        "readable": caller.readable(d.ref()),
        "drifted": bool(d.schema_missing),
        "created_by": d.created_by,
        "owner_name": owner_name,
        "updated_at": _iso(d.updated_at),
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
    data_type: str
    #: 用字段编码写的表达式，和给人看的（字段换成显示名）
    expr: str
    display: str
    description: str | None
    cols: list[str]
    error: str | None
    warnings: list[str]


class DatasetFieldOut(TypedDict):
    code: str
    label: str
    kind: str
    hidden: bool
    order_by: str | None
    db_type: str
    missing: bool


class TableDrift(TypedDict):
    missing: list[str]
    added: list[str]
    ignored: list[str]
    checked_at: str | None
    snapshot: list[dict[str, str]]


class DatasetOut(DatasetHead):
    time_field: str | None
    time_grain: str | None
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
                "data_type": m.data_type,
                "expr": m.expr_text,
                "display": display,
                "description": m.description,
                "cols": cols,
                "error": error,
                "warnings": warnings,
            }
        )
    return {
        **_dataset_head(d, caller, conn_name, owner_name),
        "time_field": d.time_field,
        "time_grain": d.time_grain,
        "fields": [
            {
                "code": f.code,
                "label": f.label,
                "kind": f.kind,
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
            "checked_at": _iso(d.schema_checked_at),
            "snapshot": list(d.schema_snapshot or []),
        },
    }


class DefinitionField(TypedDict):
    code: str
    label: str
    kind: str
    hidden: bool


class DefinitionMetric(TypedDict):
    metric_uuid: str
    name: str
    data_type: str
    description: str | None
    display: str | None
    cols: list[str]
    error: str | None


class DefinitionOut(TypedDict):
    dataset_uuid: str
    name: str
    visibility: str
    readable: bool
    time_field: str | None
    time_grain: str | None
    missing: list[str]
    fields: list[DefinitionField]
    metrics: list[DefinitionMetric]


def definition_view(defn: DatasetDef, readable: bool) -> DefinitionOut:
    """看板、编辑器用的数据集定义（不含表结构快照）。"""
    return {
        "dataset_uuid": str(defn.dataset_uuid),
        "name": defn.name,
        "visibility": defn.visibility.value,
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
    query: dict[str, Any]
    view: dict[str, Any]
    width: int
    height: int
    card_style: dict[str, Any] | None
    position: int


def chart_view(c: Chart) -> ChartOut:
    return {
        "chart_uuid": str(c.chart_uuid),
        "title": c.title,
        "query": c.query,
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
    status: str
    owner_uid: str
    owner_name: str
    mine: bool
    editable: bool
    starred: bool
    charts_count: int
    updated_at: str | None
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
        "status": d.status,
        "owner_uid": d.owner_uid,
        "owner_name": owner_name or d.owner_uid,
        "mine": d.owner_uid == caller.operator_uid,
        "editable": d.editable_by(caller),
        "starred": starred,
        "charts_count": len(d.charts) if charts is None else charts,
        "updated_at": _iso(d.updated_at),
        "published_at": _iso(d.published_at),
        "version": d.row_version,
    }


class BoardFilterOut(TypedDict):
    filter_uuid: str
    kind: str
    title: str
    field_code: str | None
    props: dict[str, Any]
    links: dict[str, Any]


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
                "kind": f.kind,
                "title": f.title,
                "field_code": f.field_code,
                "props": f.props or {},
                "links": f.links or {},
            }
            for f in d.filters
        ],
        "datasets": datasets,
    }
