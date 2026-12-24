"""SnapshotBoard：SQL 查出来的数放在指标端口上，等 Prometheus 来取。

    biz_model_cost{config="<配置编号>", d_tenant_name="企业甲", d_model="模型 A"} 8030
    sql_metric_consecutive_failures{name="企业本月模型费用偏高"} 0

★ 只在内存里：Prometheus 来取时不碰数据库。数据由 CollectJob 每几秒换一次，多副本时各副本看到的
  一样（规则里先 max by 并成一份）。
★ 数太旧就不给了：宁可没有数，也不拿旧数说「没超」。
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime

from atlas_base import utcnow
from prometheus_client.core import GaugeMetricFamily, Metric
from prometheus_client.registry import Collector

from .model import Snapshot, label_of, metric_name

__all__ = ["SnapshotBoard"]


class SnapshotBoard(Collector):
    def __init__(
        self, stale_runs: Callable[[], int], clock: Callable[[], datetime] = utcnow
    ) -> None:
        self._stale_runs = stale_runs
        self._clock = clock
        self._snapshots: list[Snapshot] = []

    def replace(self, snapshots: list[Snapshot]) -> None:
        self._snapshots = snapshots

    def describe(self) -> Iterable[Metric]:
        return ()

    def collect(self) -> Iterator[Metric]:
        now, stale_runs = self._clock(), self._stale_runs()
        failing = GaugeMetricFamily(
            "sql_metric_consecutive_failures", "一段 SQL 连着几次没跑成", labels=["name"]
        )
        # 同名的列可能出现在几条配置里、维度还不一样：一个指标名只能有一组说明，按名字归拢
        families: dict[str, Metric] = {}
        for snap in self._snapshots:
            failing.add_metric([snap.name], snap.failures)
            if not snap.usable(now, stale_runs):
                continue
            for value in snap.spec.values:
                name = metric_name(value)
                family = families.setdefault(name, Metric(name, "监控告警平台查出来的数", "gauge"))
                for row in snap.rows:
                    number = row[value]
                    if not isinstance(number, int | float) or not math.isfinite(number):
                        continue
                    labels = {label_of(d): str(row[d]) for d in snap.spec.dimensions}
                    family.add_sample(
                        name, {"config": str(snap.config_uuid), **labels}, float(number)
                    )
        yield failing
        yield from families.values()
