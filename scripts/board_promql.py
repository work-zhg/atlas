from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

import yaml
from atlas_report.access import Visibility
from atlas_report.datasets import (
    TIME_FIELD,
    DatasetDef,
    FieldDef,
    FieldKind,
    Language,
    MetricDef,
    Origin,
    PromExpr,
    TimeGrain,
)
from atlas_report.presets import HOST_CONTAINER
from atlas_report.presets.spec import PresetChart, PresetDataset
from atlas_report.query import Condition, DimRef, StructuredQuery
from atlas_report.query.promql import PromCompiler

MB = 1024**2
NOW = datetime(2026, 1, 2, tzinfo=UTC)
SAMPLES = 120


def _pod(namespace: str, pod: str, container: str, limit: int, rss: str = "") -> dict[str, str]:
    who = f'namespace="{namespace}", pod="{pod}", container="{container}"'
    out = {
        f'kube_pod_container_resource_limits{{{who}, resource="memory"}}': f"{limit}x{SAMPLES}",
        f'kube_pod_container_resource_limits{{{who}, resource="cpu"}}': f"2x{SAMPLES}",
        f"kube_pod_container_status_restarts_total{{{who}}}": f"0x{SAMPLES}",
    }
    if rss:
        out[f"container_memory_rss{{{who}}}"] = rss
        out[f"container_cpu_usage_seconds_total{{{who}}}"] = f"0+7.5x{SAMPLES}"
    return out


KNOWLEDGE = "atlas-knowledge-6d9f7c5b84-x2x4z"
SERIES = {
    **_pod(
        "atlas-system", "atlas-server-74dd6c9b9-bcdfg", "server", 1024 * MB, f"{256 * MB}x{SAMPLES}"
    ),
    **_pod(
        "atlas-system",
        "atlas-server-74dd6c9b9-hjklm",
        "server",
        1024 * MB,
        f"{512 * MB}x19 {960 * MB} {512 * MB}x{SAMPLES - 21}",
    ),
    **_pod("atlas-system", KNOWLEDGE, "knowledge", 512 * MB, f"{128 * MB}x{SAMPLES}"),
    **_pod("atlas-sbx", "sbx-7f3a", "sandbox", 2048 * MB, f"{256 * MB}x{SAMPLES}"),
    **_pod("atlas-system", "atlas-report-migrate-q9w2k", "migrate", 512 * MB),
    **_pod("gitea", "gitea-0", "gitea", 512 * MB, f"{256 * MB}x{SAMPLES}"),
    'node_memory_MemAvailable_bytes{node="n1", job="node"}': f"{4096 * MB}x{SAMPLES}",
    'node_memory_MemTotal_bytes{node="n1", job="node"}': f"{16384 * MB}x{SAMPLES}",
    'node_cpu_seconds_total{node="n1", cpu="0", mode="idle"}': f"0x{SAMPLES}",
    'node_cpu_seconds_total{node="n1", cpu="1", mode="idle"}': f"0+30x{SAMPLES}",
    'node_filesystem_avail_bytes{node="n1", job="node", mountpoint="/"}': f"25x{SAMPLES}",
    'node_filesystem_size_bytes{node="n1", job="node", mountpoint="/"}': f"100x{SAMPLES}",
    f'kube_pod_container_status_restarts_total{{namespace="atlas-system", pod="{KNOWLEDGE}",'
    ' container="knowledge"}': f"0x59 1x{SAMPLES - 60}",
    'kube_pod_container_status_last_terminated_reason{namespace="atlas-system",'
    f' pod="{KNOWLEDGE}", container="knowledge", reason="OOMKilled"}}': f"_x59 1x{SAMPLES - 60}",
}


def _definition(ds: PresetDataset) -> DatasetDef:
    labels = {TIME_FIELD: "时间", **ds.labels}
    return DatasetDef(
        dataset_uuid=_id(ds.code),
        origin=Origin.METRICS,
        lang=Language.PROMQL,
        conn_uuid=None,
        sql="",
        views=(),
        name=ds.name,
        visibility=Visibility.PUBLIC,
        version=1,
        time_field=TIME_FIELD,
        time_grain=TimeGrain.MINUTE,
        fields={
            c: FieldDef(
                c, t, FieldKind.TIME if c == TIME_FIELD else FieldKind.DIMENSION, False, None, ""
            )
            for c, t in labels.items()
        },
        metrics={
            _id(ds.code, m.code): MetricDef(
                _id(ds.code, m.code), m.name, m.data_type, "", None, PromExpr(m.promql, m.rollup)
            )
            for m in ds.metrics
        },
    )


def _id(*parts: str) -> UUID:
    return uuid5(NAMESPACE_URL, "/".join(parts))


DATASETS = {d.code: _definition(d) for d in HOST_CONTAINER.datasets}
CHARTS: dict[str, PresetChart] = {c.code: c for c in HOST_CONTAINER.charts}


def promql(chart: str, hours: int = 1, service: str | None = None) -> str:
    c = CHARTS[chart]
    q = StructuredQuery(
        dataset=_id(c.dataset),
        dims=[DimRef(field=d) for d in c.dims],
        metrics=[_id(c.dataset, m) for m in c.metrics],
    )
    since = (NOW - timedelta(hours=hours)).isoformat()
    where = [Condition(field=TIME_FIELD, op="range", values=[since, NOW.isoformat()])]
    if service:
        where.append(Condition(field="service", op="in", values=[service]))
    return PromCompiler.compile(DATASETS[c.dataset], q, where, NOW).promql


def expect(at: str, query: str, *rows: tuple[dict[str, str], float]) -> dict[str, Any]:
    def text(labels: dict[str, str]) -> str:
        return "{" + ", ".join(f'{k}="{v}"' for k, v in labels.items()) + "}"

    return {
        "expr": query,
        "eval_time": at,
        "exp_samples": [{"labels": text(labels), "value": value} for labels, value in rows],
    }


def row(value: float, metric: int = 0, **labels: str) -> tuple[dict[str, str], float]:
    return {**labels, "__metric__": str(metric)}, value


def table(service: str, *values: float) -> list[tuple[dict[str, str], float]]:
    return [row(v, i, service=service) for i, v in enumerate(values)]


CASES = [
    expect("1h", promql("kpi_memory"), row(0.75)),
    expect("1h", promql("kpi_cpu"), row(0.5)),
    expect("1h", promql("kpi_disk"), row(0.75)),
    expect("1h", promql("kpi_restarts"), row(1)),
    expect(
        "1h",
        promql("memory_now"),
        row(0.5, service="agent"),
        row(0.25, service="knowledge"),
        row(0.125, service="sandbox"),
    ),
    expect("10m", promql("memory_top", service="agent"), row(0.9375, service="agent")),
    expect("12m30s", promql("memory_top", 24, "agent"), row(0.9375, service="agent")),
    expect("20m", promql("memory_top", 24, "agent"), row(0.5, service="agent")),
    expect("1h", promql("memory_bytes"), row(1152 * MB), row(4608 * MB, 1)),
    expect("1h", promql("cpu_top", service="agent"), row(0.5, service="agent")),
    expect(
        "1h",
        promql("services"),
        *table("agent", 0.5, 768 * MB, 2048 * MB, 0.5, 0),
        *table("knowledge", 0.25, 128 * MB, 512 * MB, 0.25, 1),
        *table("sandbox", 0.125, 256 * MB, 2048 * MB, 0.25, 0),
    ),
    expect(
        "1h", promql("restarts"), row(1, service="knowledge", pod=KNOWLEDGE, reason="OOMKilled")
    ),
]


def main() -> None:
    test = {
        "interval": "30s",
        "input_series": [{"series": s, "values": v} for s, v in SERIES.items()],
        "promql_expr_test": CASES,
    }
    out = {"evaluation_interval": "30s", "fuzzy_compare": True, "tests": [test]}
    yaml.safe_dump(out, sys.stdout, allow_unicode=True)


if __name__ == "__main__":
    main()
