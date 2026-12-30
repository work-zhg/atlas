from __future__ import annotations

from collections.abc import Iterable, Sequence

from prometheus_client.core import GaugeMetricFamily, Metric
from prometheus_client.registry import Collector

__all__ = ["EvaluationBoard"]

KEEPS_FAILING = 3


class EvaluationBoard(Collector):
    def __init__(self) -> None:
        self._failing = 0

    def replace(self, failures: Sequence[int]) -> None:
        self._failing = sum(n >= KEEPS_FAILING for n in failures)

    def describe(self) -> Iterable[Metric]:
        return ()

    def collect(self) -> Iterable[Metric]:
        family = GaugeMetricFamily(
            "business_alert_failing_companies", "业务告警连续 3 次没算成的企业数"
        )
        family.add_metric([], self._failing)
        yield family
