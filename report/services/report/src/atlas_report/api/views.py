"""接口返回的形状：表里的行 → JSON。密码一律不出现。"""

from __future__ import annotations

from typing import Any

from ..access import Caller
from ..connections import KIND_TEXT, Connection, DbKind
from ..dashboards import Chart, Dashboard
from ..datasets import Dataset, DatasetDef, MetricExpr
from ..datasets.expr import ExprError

__all__ = [
    "chart_view",
    "connection_view",
    "dashboard_view",
    "dataset_brief",
    "dataset_view",
    "definition_view",
]


def _iso(v: Any) -> str | None:
    return v.isoformat() if v is not None else None


def connection_view(c: Connection, datasets: int | None = None) -> dict[str, Any]:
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


def dataset_brief(
    d: Dataset, caller: Caller, *, conn_name: str | None = None, owner_name: str | None = None
) -> dict[str, Any]:
    return {
        "dataset_uuid": str(d.dataset_uuid),
        "name": d.name,
        "description": d.description,
        "conn_uuid": str(d.conn_uuid),
        "conn_name": conn_name,
        "table": d.table_name,
        "visibility": d.visibility,
        "readable": caller.readable(d.ref()),
        "fields": len(d.fields),
        "metrics": len(d.metrics),
        "drifted": bool(d.schema_missing),
        "created_by": d.created_by,
        "owner_name": owner_name,
        "updated_at": _iso(d.updated_at),
        "version": d.row_version,
    }


def dataset_view(
    d: Dataset, caller: Caller, *, conn_name: str | None = None, owner_name: str | None = None
) -> dict[str, Any]:
    labels = {f.code: f.label for f in d.fields}
    metrics = []
    for m in d.metrics:
        try:
            expr = MetricExpr.parse(m.expr, d.fields)
            display, error, cols, warnings = (
                expr.display(labels),
                None,
                list(expr.cols),
                list(expr.warnings),
            )
        except ExprError as exc:
            display, error, cols, warnings = m.expr, exc.message, [], []
        metrics.append(
            {
                "metric_uuid": str(m.metric_uuid),
                "name": m.name,
                "data_type": m.data_type,
                "expr": m.expr,
                "display": display,
                "description": m.description,
                "cols": cols,
                "error": error,
                "warnings": warnings,
            }
        )
    return {
        **dataset_brief(d, caller, conn_name=conn_name, owner_name=owner_name),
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


def definition_view(defn: DatasetDef, readable: bool) -> dict[str, Any]:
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


def chart_view(c: Chart) -> dict[str, Any]:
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


def dashboard_view(
    d: Dashboard,
    caller: Caller,
    *,
    charts: int | None = None,
    starred: bool = False,
    owner_name: str | None = None,
    full: bool = False,
) -> dict[str, Any]:
    """charts：列表不取图表本身，把数好的张数传进来。"""
    out: dict[str, Any] = {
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
    if full:
        out["style"] = d.style or {}
        out["charts"] = [chart_view(c) for c in d.charts]
        out["filters"] = [
            {
                "filter_uuid": str(f.filter_uuid),
                "kind": f.kind,
                "title": f.title,
                "field_code": f.field_code,
                "props": f.props or {},
                "links": f.links or {},
            }
            for f in d.filters
        ]
    return out
