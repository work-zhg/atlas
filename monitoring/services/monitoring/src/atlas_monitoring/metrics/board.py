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
