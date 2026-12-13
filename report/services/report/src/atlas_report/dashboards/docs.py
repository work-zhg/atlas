"""看板的编辑文档：看板编辑、图表编辑器交上来的整份内容（接口也直接用它）。"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from ..query import StructuredQuery
from .model import CHART_TYPES

__all__ = ["ChartDoc", "DashboardDoc", "FilterDoc"]


class ChartDoc(BaseModel):
    #: 为空 = 新图
    chart_uuid: UUID | None = None
    title: str = ""
    query: StructuredQuery
    #: 形式（type）、每个位置放什么（slots）、显示选项（options）、指标在这张图里的名字和格式
    #: （metric_props）、图例位置（legend）……前端按它画，这里只核对形式
    view: dict[str, Any]
    width: int = Field(default=6, ge=1, le=12)
    height: int = Field(default=270, ge=60, le=2000)
    card_style: dict[str, Any] | None = None

    @field_validator("view")
    @classmethod
    def _type(cls, v: dict[str, Any]) -> dict[str, Any]:
        if v.get("type") not in CHART_TYPES:
            raise ValueError(f"图表形式只能是：{'、'.join(sorted(CHART_TYPES))}")
        return v


class FilterDoc(BaseModel):
    filter_uuid: UUID | None = None
    kind: Literal["time", "dimension"]
    title: str
    field_code: str | None = None
    props: dict[str, Any] = Field(default_factory=dict)
    #: {chart_uuid: 字段编码 | null}
    links: dict[str, str | None] = Field(default_factory=dict)


class DashboardDoc(BaseModel):
    name: str
    description: str | None = None
    group: str | None = None
    style: dict[str, Any] = Field(default_factory=dict)
    #: 按排版顺序
    charts: list[ChartDoc] = Field(default_factory=list)
    filters: list[FilterDoc] = Field(default_factory=list)
