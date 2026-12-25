"""「主机与容器」看板的 PromQL 算得对不对：写一份 promtool 的测试文件，check_alerts.sh 交给真的
Prometheus 算。

    uv run python scripts/board_promql.py > 某处/board.test.yaml

单元测试里的 Prometheus 是替身，不会算 PromQL；这里的查询是报表服务按图的定义生成的那一句，
下面是手算的结果。假数据里有意放了：两个副本、只待了 30 秒的尖峰、重启过的、跑完了的一次性任务、
不归平台管的命名空间。
"""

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
    DatasetSource,
    FieldDef,
    FieldKind,
    MetricDef,
    PromExpr,
    TimeGrain,
)
from atlas_report.presets import HOST_CONTAINER
from atlas_report.presets.spec import PresetChart, PresetDataset
from atlas_report.query import Condition, DimRef, StructuredQuery
from atlas_report.query.promql import PromCompiler

MB = 1024**2
NOW = datetime(2026, 1, 2, tzinfo=UTC)
#: 每 30 秒一个采样，共 1 小时
SAMPLES = 120


def _pod(namespace: str, pod: str, container: str, limit: int, rss: str = "") -> dict[str, str]:
    """一个容器的几条序列。rss 不给 = 跑完了，只剩登记信息。"""
    who = f'namespace="{namespace}", pod="{pod}", container="{container}"'
    out = {
        f'kube_pod_container_resource_limits{{{who}, resource="memory"}}': f"{limit}x{SAMPLES}",
        f'kube_pod_container_resource_limits{{{who}, resource="cpu"}}': f"2x{SAMPLES}",
        f"kube_pod_container_status_restarts_total{{{who}}}": f"0x{SAMPLES}",
    }
    if rss:
        out[f"container_memory_rss{{{who}}}"] = rss
        # 30 秒用掉 7.5 秒 CPU：0.25 核
        out[f"container_cpu_usage_seconds_total{{{who}}}"] = f"0+7.5x{SAMPLES}"
    return out


KNOWLEDGE = "atlas-knowledge-6d9f7c5b84-x2x4z"
SERIES = {
    # 对话服务的两个副本：第二个在 10 分钟那一刻冲到 960 MB，只有一个采样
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
    # 跑完了的迁移任务：不占内存，不该出现
    **_pod("atlas-system", "atlas-report-migrate-q9w2k", "migrate", 512 * MB),
    # 不归平台管
    **_pod("gitea", "gitea-0", "gitea", 512 * MB, f"{256 * MB}x{SAMPLES}"),
    'node_memory_MemAvailable_bytes{node="n1", job="node"}': f"{4096 * MB}x{SAMPLES}",
    'node_memory_MemTotal_bytes{node="n1", job="node"}': f"{16384 * MB}x{SAMPLES}",
    # 两个核，一个全忙、一个全闲
    'node_cpu_seconds_total{node="n1", cpu="0", mode="idle"}': f"0x{SAMPLES}",
    'node_cpu_seconds_total{node="n1", cpu="1", mode="idle"}': f"0+30x{SAMPLES}",
    'node_filesystem_avail_bytes{node="n1", job="node", mountpoint="/"}': f"25x{SAMPLES}",
    'node_filesystem_size_bytes{node="n1", job="node", mountpoint="/"}': f"100x{SAMPLES}",
    # 知识库半小时那一刻重启过一次
    f'kube_pod_container_status_restarts_total{{namespace="atlas-system", pod="{KNOWLEDGE}",'
    ' container="knowledge"}': f"0x59 1x{SAMPLES - 60}",
    'kube_pod_container_status_last_terminated_reason{namespace="atlas-system",'
    f' pod="{KNOWLEDGE}", container="knowledge", reason="OOMKilled"}}': f"_x59 1x{SAMPLES - 60}",
}


def _definition(ds: PresetDataset) -> DatasetDef:
    labels = {TIME_FIELD: "时间", **ds.labels}
    return DatasetDef(
        dataset_uuid=_id(ds.code),
        conn_uuid=_id("conn"),
        source=DatasetSource.PROMQL,
        table="",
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
                _id(ds.code, m.code), m.name, m.data_type, None, PromExpr(m.promql, m.rollup)
            )
            for m in ds.metrics
        },
        missing=frozenset(),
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
    # 几个副本看最高的那个
    expect(
        "1h",
        promql("memory_now"),
        row(0.5, service="agent"),
        row(0.25, service="knowledge"),
        row(0.125, service="sandbox"),
    ),
    # 看 1 小时一格 30 秒，看 24 小时一格 5 分钟：尖峰都在，不会被平均掉、漏掉
    expect("10m", promql("memory_top", service="agent"), row(0.9375, service="agent")),
    expect("12m30s", promql("memory_top", 24, "agent"), row(0.9375, service="agent")),
    expect("20m", promql("memory_top", 24, "agent"), row(0.5, service="agent")),
    # 用量和上限是几个副本相加；跑完的任务、别的命名空间不算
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
    # fuzzy_compare：不计较浮点数的最后一位
    out = {"evaluation_interval": "30s", "fuzzy_compare": True, "tests": [test]}
    yaml.safe_dump(out, sys.stdout, allow_unicode=True)


if __name__ == "__main__":
    main()
