from __future__ import annotations

from collections.abc import Iterable

from prometheus_client.core import GaugeMetricFamily, Metric
from prometheus_client.registry import Collector

__all__ = ["EvaluationBoard"]


class EvaluationBoard(Collector):
    def __init__(self) -> None:
        self._failing = 0

    def replace(self, failing: int) -> None:
        self._failing = failing

    def describe(self) -> Iterable[Metric]:
        return ()

    def collect(self) -> Iterable[Metric]:
        family = GaugeMetricFamily(
            "business_alert_failing_companies",
            "告警规则连续 3 次没算成、落后超过 30 分钟，或分析库连不上的企业数",
        )
        family.add_metric([], self._failing)
        yield family
