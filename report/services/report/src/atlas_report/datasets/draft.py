from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

from ..access import Visibility
from ..errors import Invalid
from ..i18n import t
from ..sources import Language, Origin
from .promql import Rollup

__all__ = ["METRICS_MAX", "DatasetDraft", "MetricDraft"]

METRICS_MAX = 30


@dataclass(frozen=True)
class MetricDraft:
    name: str
    expr: str
    unit: str = ""
    rollup: Rollup | None = None
    metric_uuid: UUID | None = None


@dataclass(frozen=True)
class DatasetDraft:
    name: str
    visibility: Visibility
    origin: Origin
    metrics: Sequence[MetricDraft]
    conn_uuid: UUID | None = None
    query: str = ""
    labels: dict[str, str] = field(default_factory=dict)

    def checked(self, language: Language) -> None:
        if not self.name.strip():
            raise Invalid("NAME_REQUIRED", t("dataset.nameRequired"))
        if language is Language.PROMQL and not self.metrics:
            raise Invalid("METRIC_REQUIRED", t("metric.oneRequired"))
        if len(self.metrics) > METRICS_MAX:
            raise Invalid("TOO_MANY_METRICS", t("metric.tooMany", count=METRICS_MAX))
        seen: set[str] = set()
        for m in self.metrics:
            name = m.name.strip()
            if not name:
                raise Invalid("NAME_REQUIRED", t("metric.nameRequired"))
            if name in seen:
                raise Invalid("DUPLICATE_METRIC", t("metric.nameRepeated", name=name))
            seen.add(name)
