"""一个预置怎么写。编码（code）定下来就不改：看板、图、数据集的编号由企业和编码算出来，
重新安装还是同一个，收藏、复制出去的图、发给别人的链接都不会断。
"""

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
    #: 标签 → 显示名
    labels: dict[str, str]
    metrics: tuple[PresetMetric, ...]


@dataclass(frozen=True)
class RefLine:
    """图上画一条横线，指标卡上是超过就变色的那个数。"""

    value: float
    label: str


@dataclass(frozen=True)
class PresetChart:
    code: str
    title: str
    #: 哪个数据集、哪几个指标（都写编码）
    dataset: str
    type: str
    metrics: tuple[str, ...]
    dims: tuple[str, ...] = ()
    width: int = 6
    height: int = 270
    sort: tuple[str, Literal["asc", "desc"]] | None = None
    top: int | None = None
    refs: tuple[RefLine, ...] = ()
    #: 指标在这张图里叫什么（不写就用指标的名字）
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
