from __future__ import annotations

from ..dashboards import MINUTE_PRESETS
from ..datasets import TIME_FIELD, DataType, Rollup
from ..i18n import t
from .spec import PresetBoard, PresetChart, PresetDataset, PresetFilter, PresetMetric, RefLine

__all__ = ["DISK_LINE", "HOST_CONTAINER", "MEMORY_LINE"]

MEMORY_LINE = 0.9
DISK_LINE = 0.75

_OURS = 'namespace=~"atlas-.+"'
_R = "[bcdfghjklmnpqrstvwxz2456789]"
_POD = f"(?:atlas-)?(.+?)(?:(?:-{_R}{{5,10}}|-[0-9]+)?-{_R}{{5}}|-[0-9]+)"


def _by_service(expr: str) -> str:
    return f"""label_replace(label_replace(label_replace(label_replace(
{expr},
"service", "$1", "pod", "(?:atlas-)?(.+)"),
"service", "$1", "pod", "{_POD}"),
"service", "agent", "service", "server"),
"service", "sandbox", "namespace", "atlas-(sbx|cli)")"""


_USED = f"max by (namespace, pod, container) (container_memory_rss{{{_OURS}}})"
_LIMIT = (
    "max by (namespace, pod, container)"
    f' (kube_pod_container_resource_limits{{resource="memory", {_OURS}}})'
    f" and on (namespace, pod, container) {_USED}"
)
_RESTARTS = (
    "round(max by (namespace, pod, container)"
    f" (increase(kube_pod_container_status_restarts_total{{{_OURS}}}[24h])))"
)
_ALIVE_RESTARTS = f"{_RESTARTS} > 0\nor {_RESTARTS} and on (namespace, pod, container) ({_USED})"

CONTAINERS = PresetDataset(
    code="containers",
    name=t("preset.containers"),
    description=t("preset.containersAbout"),
    labels={
        "service": t("preset.service"),
        "namespace": t("preset.namespace"),
        "pod": t("preset.replica"),
        "container": t("preset.container"),
    },
    metrics=(
        PresetMetric(
            "memory_ratio",
            t("preset.memoryUsage"),
            DataType.PERCENT,
            Rollup.MAX,
            _by_service(f"{_USED} / on (namespace, pod, container) ({_LIMIT})"),
            t("preset.memoryUsageAbout"),
        ),
        PresetMetric(
            "memory_used",
            t("preset.memoryUsed"),
            DataType.BYTES,
            Rollup.SUM,
            _by_service(_USED),
            t("preset.memoryUsedAbout"),
        ),
        PresetMetric(
            "memory_limit",
            t("preset.memoryLimit"),
            DataType.BYTES,
            Rollup.SUM,
            _by_service(_LIMIT),
            t("preset.memoryLimitAbout"),
        ),
        PresetMetric(
            "cpu_used",
            t("preset.cpuUsed"),
            DataType.DECIMAL,
            Rollup.SUM,
            _by_service(
                "sum by (namespace, pod, container)"
                f" (rate(container_cpu_usage_seconds_total{{{_OURS}}}[2m]))"
            ),
            t("preset.cpuUsedAbout"),
        ),
        PresetMetric(
            "restarts",
            t("preset.restartsInDay"),
            DataType.INTEGER,
            Rollup.SUM,
            _by_service(_ALIVE_RESTARTS),
        ),
    ),
)

RESTARTS = PresetDataset(
    code="restarts",
    name=t("preset.restarted"),
    description=t("preset.restartedAbout"),
    labels={
        "service": t("preset.service"),
        "namespace": t("preset.namespace"),
        "pod": t("preset.replica"),
        "container": t("preset.container"),
        "reason": t("preset.exitReason"),
    },
    metrics=(
        PresetMetric(
            "restarts",
            t("preset.restarts"),
            DataType.INTEGER,
            Rollup.SUM,
            _by_service(
                f"({_RESTARTS} > 0)\n* on (namespace, pod, container) group_left (reason)"
                f" kube_pod_container_status_last_terminated_reason{{{_OURS}}}"
            ),
        ),
    ),
)

HOSTS = PresetDataset(
    code="hosts",
    name=t("preset.hosts"),
    description=t("preset.hostsAbout"),
    labels={"node": t("preset.host")},
    metrics=(
        PresetMetric(
            "memory_ratio",
            t("preset.memoryUsage"),
            DataType.PERCENT,
            Rollup.MAX,
            "max by (node) (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)",
            t("preset.highestHost"),
        ),
        PresetMetric(
            "cpu_ratio",
            t("preset.cpuUsage"),
            DataType.PERCENT,
            Rollup.MAX,
            '1 - avg by (node) (rate(node_cpu_seconds_total{mode="idle"}[2m]))',
            t("preset.cpuUsageAbout"),
        ),
        PresetMetric(
            "disk_ratio",
            t("preset.diskUsage"),
            DataType.PERCENT,
            Rollup.MAX,
            'max by (node) (1 - node_filesystem_avail_bytes{job="node", mountpoint="/"}'
            ' / node_filesystem_size_bytes{job="node", mountpoint="/"})',
            t("preset.diskUsageAbout"),
        ),
    ),
)

_MEMORY = RefLine(MEMORY_LINE, t("preset.alert90"))
_DISK = RefLine(DISK_LINE, t("preset.alert75"))

HOST_CONTAINER = PresetBoard(
    code="host-container",
    name=t("preset.board"),
    description=t("preset.boardAbout"),
    group=t("preset.monitoring"),
    datasets=(CONTAINERS, RESTARTS, HOSTS),
    filters=(
        PresetFilter(
            "time",
            "time",
            t("preset.time"),
            None,
            {"grain": "minute", "presets": list(MINUTE_PRESETS), "default": "1h"},
        ),
        PresetFilter(
            "service", "dimension", t("preset.service"), "service", {"mode": "multi", "default": []}
        ),
    ),
    charts=(
        PresetChart(
            "kpi_memory",
            t("preset.hostMemory"),
            "hosts",
            "Kpi",
            ("memory_ratio",),
            width=3,
            height=110,
            spark=True,
        ),
        PresetChart(
            "kpi_cpu",
            t("preset.hostCpu"),
            "hosts",
            "Kpi",
            ("cpu_ratio",),
            width=3,
            height=110,
            spark=True,
        ),
        PresetChart(
            "kpi_disk",
            t("preset.diskUsage"),
            "hosts",
            "Kpi",
            ("disk_ratio",),
            width=3,
            height=110,
            refs=(_DISK,),
            spark=True,
        ),
        PresetChart(
            "kpi_restarts",
            t("preset.restartsInDay"),
            "containers",
            "Kpi",
            ("restarts",),
            width=3,
            height=110,
            spark=True,
        ),
        PresetChart(
            "memory_top",
            t("preset.topMemory"),
            "containers",
            "Line",
            ("memory_ratio",),
            (TIME_FIELD, "service"),
            width=8,
            height=300,
            top=5,
            refs=(_MEMORY,),
        ),
        PresetChart(
            "memory_now",
            t("preset.memoryNow"),
            "containers",
            "Bar",
            ("memory_ratio",),
            ("service",),
            width=4,
            height=300,
            sort=("m0", "desc"),
            top=10,
        ),
        PresetChart(
            "memory_bytes",
            t("preset.memoryAndLimit"),
            "containers",
            "Line",
            ("memory_used", "memory_limit"),
            (TIME_FIELD,),
        ),
        PresetChart(
            "cpu_top",
            t("preset.topCpu"),
            "containers",
            "Line",
            ("cpu_used",),
            (TIME_FIELD, "service"),
            top=5,
        ),
        PresetChart(
            "disk",
            t("preset.diskUsage"),
            "hosts",
            "Line",
            ("disk_ratio",),
            (TIME_FIELD, "node"),
            refs=(_DISK,),
        ),
        PresetChart(
            "host",
            t("preset.hostTrend"),
            "hosts",
            "Line",
            ("memory_ratio", "cpu_ratio"),
            (TIME_FIELD,),
        ),
        PresetChart(
            "services",
            t("preset.servicesNow"),
            "containers",
            "Table",
            ("memory_ratio", "memory_used", "memory_limit", "cpu_used", "restarts"),
            ("service",),
            width=12,
            height=420,
            sort=("m0", "desc"),
            names={"cpu_used": t("preset.cpuCores"), "restarts": t("preset.dayRestarts")},
        ),
        PresetChart(
            "restarts",
            t("preset.restartLog"),
            "restarts",
            "Table",
            ("restarts",),
            ("service", "pod", "reason"),
            width=12,
            height=220,
            sort=("m0", "desc"),
        ),
    ),
)
