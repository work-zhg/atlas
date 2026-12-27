from __future__ import annotations

from ..dashboards import MINUTE_PRESETS
from ..datasets import TIME_FIELD, DataType, Rollup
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
    name="容器资源",
    description="容器的内存、CPU 和重启次数，每 30 秒采集一次，保留 15 天",
    labels={
        "service": "服务",
        "namespace": "命名空间",
        "pod": "副本",
        "container": "容器",
    },
    metrics=(
        PresetMetric(
            "memory_ratio",
            "内存使用率",
            DataType.PERCENT,
            Rollup.MAX,
            _by_service(f"{_USED} / on (namespace, pod, container) ({_LIMIT})"),
            "进程内存 ÷ 内存上限；多副本取最大值",
        ),
        PresetMetric(
            "memory_used",
            "内存使用量",
            DataType.BYTES,
            Rollup.SUM,
            _by_service(_USED),
            "进程内存，不含文件缓存；多副本求和",
        ),
        PresetMetric(
            "memory_limit",
            "内存上限",
            DataType.BYTES,
            Rollup.SUM,
            _by_service(_LIMIT),
            "达到上限后容器会重启；多副本求和",
        ),
        PresetMetric(
            "cpu_used",
            "CPU 用量",
            DataType.DECIMAL,
            Rollup.SUM,
            _by_service(
                "sum by (namespace, pod, container)"
                f" (rate(container_cpu_usage_seconds_total{{{_OURS}}}[2m]))"
            ),
            "使用的 CPU 核数，2 分钟平均；多副本求和",
        ),
        PresetMetric(
            "restarts",
            "近 24 小时重启次数",
            DataType.INTEGER,
            Rollup.SUM,
            _by_service(_ALIVE_RESTARTS),
        ),
    ),
)

RESTARTS = PresetDataset(
    code="restarts",
    name="容器重启",
    description="近 24 小时内重启过的容器及退出原因",
    labels={
        "service": "服务",
        "namespace": "命名空间",
        "pod": "副本",
        "container": "容器",
        "reason": "退出原因",
    },
    metrics=(
        PresetMetric(
            "restarts",
            "重启次数",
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
    name="主机资源",
    description="主机的内存、CPU 和系统盘，每 30 秒采集一次，保留 15 天",
    labels={"node": "主机"},
    metrics=(
        PresetMetric(
            "memory_ratio",
            "内存使用率",
            DataType.PERCENT,
            Rollup.MAX,
            "max by (node) (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)",
            "多台主机取最大值",
        ),
        PresetMetric(
            "cpu_ratio",
            "CPU 使用率",
            DataType.PERCENT,
            Rollup.MAX,
            '1 - avg by (node) (rate(node_cpu_seconds_total{mode="idle"}[2m]))',
            "全部核的 2 分钟平均值；多台主机取最大值",
        ),
        PresetMetric(
            "disk_ratio",
            "磁盘使用率",
            DataType.PERCENT,
            Rollup.MAX,
            'max by (node) (1 - node_filesystem_avail_bytes{job="node", mountpoint="/"}'
            ' / node_filesystem_size_bytes{job="node", mountpoint="/"})',
            "系统盘；达到 85% 时 K8s 会清理镜像并驱逐容器",
        ),
    ),
)

_MEMORY = RefLine(MEMORY_LINE, "告警阈值 90%")
_DISK = RefLine(DISK_LINE, "告警阈值 75%")

HOST_CONTAINER = PresetBoard(
    code="host-container",
    name="主机与容器",
    description="主机与容器的资源使用和重启情况",
    group="平台监控",
    datasets=(CONTAINERS, RESTARTS, HOSTS),
    filters=(
        PresetFilter(
            "time",
            "time",
            "时间",
            None,
            {"grain": "minute", "presets": list(MINUTE_PRESETS), "default": "1h"},
        ),
        PresetFilter("service", "dimension", "服务", "service", {"mode": "multi", "default": []}),
    ),
    charts=(
        PresetChart(
            "kpi_memory",
            "主机内存使用率",
            "hosts",
            "Kpi",
            ("memory_ratio",),
            width=3,
            height=110,
            spark=True,
        ),
        PresetChart(
            "kpi_cpu",
            "主机 CPU 使用率",
            "hosts",
            "Kpi",
            ("cpu_ratio",),
            width=3,
            height=110,
            spark=True,
        ),
        PresetChart(
            "kpi_disk",
            "磁盘使用率",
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
            "近 24 小时重启次数",
            "containers",
            "Kpi",
            ("restarts",),
            width=3,
            height=110,
            spark=True,
        ),
        PresetChart(
            "memory_top",
            "内存使用率最高的 5 个服务",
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
            "当前内存使用率",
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
            "内存使用量与上限",
            "containers",
            "Line",
            ("memory_used", "memory_limit"),
            (TIME_FIELD,),
        ),
        PresetChart(
            "cpu_top",
            "CPU 用量最高的 5 个服务（核）",
            "containers",
            "Line",
            ("cpu_used",),
            (TIME_FIELD, "service"),
            top=5,
        ),
        PresetChart(
            "disk",
            "磁盘使用率",
            "hosts",
            "Line",
            ("disk_ratio",),
            (TIME_FIELD, "node"),
            refs=(_DISK,),
        ),
        PresetChart(
            "host",
            "主机内存与 CPU",
            "hosts",
            "Line",
            ("memory_ratio", "cpu_ratio"),
            (TIME_FIELD,),
        ),
        PresetChart(
            "services",
            "各服务当前用量",
            "containers",
            "Table",
            ("memory_ratio", "memory_used", "memory_limit", "cpu_used", "restarts"),
            ("service",),
            width=12,
            height=420,
            sort=("m0", "desc"),
            names={"cpu_used": "CPU（核）", "restarts": "近 24 小时重启"},
        ),
        PresetChart(
            "restarts",
            "近 24 小时重启记录",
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
