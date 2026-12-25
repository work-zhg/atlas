from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from ..datasets import DataType, Rollup
from ..query import Compare

__all__ = [
    "PresetBoard",
    "PresetChart",
    "PresetDataset",
    "PresetFilter",
    "PresetMetric",
    "RefLine",
]


@dataclass(frozen=True)
class PresetMetric:
    code: str
    name: str
    data_type: DataType
    rollup: Rollup
    promql: str
    description: str | None = None


@dataclass(frozen=True)
class PresetDataset:
    code: str
    name: str
    description: str
    labels: dict[str, str]
    metrics: tuple[PresetMetric, ...]


@dataclass(frozen=True)
class RefLine:
    value: float
    label: str


@dataclass(frozen=True)
class PresetChart:
    code: str
    title: str
    dataset: str
    type: str
    metrics: tuple[str, ...]
    dims: tuple[str, ...] = ()
    width: int = 6
    height: int = 270
    sort: tuple[str, Literal["asc", "desc"]] | None = None
    top: int | None = None
    refs: tuple[RefLine, ...] = ()
    names: dict[str, str] = field(default_factory=dict)
    compare: Compare | None = None
    spark: bool = False

    def options(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.refs:
            out["refs"] = [{"value": r.value, "label": r.label} for r in self.refs]
        if self.compare is not None:
            out["compare"] = self.compare.value
        if self.spark:
            out["spark"] = True
        if self.type == "Kpi":
            out["upBad"] = True
        return out


@dataclass(frozen=True)
class PresetFilter:
    code: str
    kind: Literal["time", "dimension"]
    title: str
    field_code: str | None
    props: dict[str, Any]


@dataclass(frozen=True)
class PresetBoard:
    code: str
    name: str
    description: str
    group: str
    datasets: tuple[PresetDataset, ...]
    filters: tuple[PresetFilter, ...]
    charts: tuple[PresetChart, ...]
