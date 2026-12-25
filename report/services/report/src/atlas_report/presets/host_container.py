"""「主机与容器」：每个容器用了多少内存和 CPU、离上限多远、有没有重启；整台机器的内存、CPU、磁盘。

★ 告警线和基础告警（deploy/local/observability/base-rules.yaml）用同一个数，内存占比的算法也一样：
  看板上过了线，告警就会响。tests/test_presets.py 会核对。
"""

from __future__ import annotations

from ..dashboards import MINUTE_PRESETS
from ..datasets import TIME_FIELD, DataType, Rollup
from .spec import PresetBoard, PresetChart, PresetDataset, PresetFilter, PresetMetric, RefLine

__all__ = ["DISK_LINE", "HOST_CONTAINER", "MEMORY_LINE"]

#: 内存占上限的比例过了它，「内存快满」会响
MEMORY_LINE = 0.9
#: 磁盘用掉的比例过了它，「磁盘偏满」会响
DISK_LINE = 0.75

#: 平台自己的命名空间
_OURS = 'namespace=~"atlas-.+"'
#: K8s 随机后缀用的字符（没有元音和 0、1、3）：用它才不会把 log-collector 的 collector 当成后缀
_R = "[bcdfghjklmnpqrstvwxz2456789]"
_POD = f"(?:atlas-)?(.+?)(?:(?:-{_R}{{5,10}}|-[0-9]+)?-{_R}{{5}}|-[0-9]+)"


def _by_service(expr: str) -> str:
    """从 Pod 名认出是哪个服务。容器名有歧义（api、worker、server），Pod 名没有。
    对话服务的 Pod 叫 atlas-server，别处都叫它 agent；沙箱的 Pod 名是随机的，都归到 sandbox。"""
    return f"""label_replace(label_replace(label_replace(
{expr},
"service", "$1", "pod", "{_POD}"),
"service", "agent", "service", "server"),
"service", "sandbox", "namespace", "atlas-(sbx|cli)")"""


_USED = f"max by (namespace, pod, container) (container_memory_rss{{{_OURS}}})"
#: 跑完就结束的一次性任务（建桶、迁移）还登记着上限，不算：它已经不占内存了
_LIMIT = (
    "max by (namespace, pod, container)"
    f' (kube_pod_container_resource_limits{{resource="memory", {_OURS}}})'
    f" and on (namespace, pod, container) {_USED}"
)
_RESTARTS = (
    "round(max by (namespace, pod, container)"
    f" (increase(kube_pod_container_status_restarts_total{{{_OURS}}}[24h])))"
)
#: 在跑的、重启过的才算
_ALIVE_RESTARTS = f"{_RESTARTS} > 0\nor {_RESTARTS} and on (namespace, pod, container) ({_USED})"

CONTAINERS = PresetDataset(
    code="containers",
    name="容器资源",
    description="平台每个容器的内存、CPU 和重启次数，30 秒采集一次，保留 15 天",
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
            "进程占着的内存 ÷ 内存上限；有几个副本时看最高的那个",
        ),
        PresetMetric(
            "memory_used",
            "内存使用量",
            DataType.BYTES,
            Rollup.SUM,
            _by_service(_USED),
            "进程占着的内存，不含读文件的缓存；几个副本相加",
        ),
        PresetMetric(
            "memory_limit",
            "内存上限",
            DataType.BYTES,
            Rollup.SUM,
            _by_service(_LIMIT),
            "用到上限容器会被重启；几个副本相加",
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
            "用了几个核，2 分钟平均；几个副本相加",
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
    description="近 24 小时重启过的容器，和上一次为什么退出",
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
    description="每台机器的内存、CPU 和系统盘，30 秒采集一次，保留 15 天",
    labels={"node": "机器"},
    metrics=(
        PresetMetric(
            "memory_ratio",
            "内存使用率",
            DataType.PERCENT,
            Rollup.MAX,
            "max by (node) (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)",
            "有几台机器时看最高的那台",
        ),
        PresetMetric(
            "cpu_ratio",
            "CPU 使用率",
            DataType.PERCENT,
            Rollup.MAX,
            '1 - avg by (node) (rate(node_cpu_seconds_total{mode="idle"}[2m]))',
            "全部核的平均，2 分钟平均；有几台机器时看最高的那台",
        ),
        PresetMetric(
            "disk_ratio",
            "磁盘使用率",
            DataType.PERCENT,
            Rollup.MAX,
            'max by (node) (1 - node_filesystem_avail_bytes{job="node", mountpoint="/"}'
            ' / node_filesystem_size_bytes{job="node", mountpoint="/"})',
            "系统盘；到 85% K8s 会删镜像、停容器",
        ),
    ),
)

_MEMORY = RefLine(MEMORY_LINE, "告警线 90%")
_DISK = RefLine(DISK_LINE, "告警线 75%")

HOST_CONTAINER = PresetBoard(
    code="host-container",
    name="主机与容器",
    description="平台的机器和容器用了多少资源、离上限多远、有没有重启",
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
