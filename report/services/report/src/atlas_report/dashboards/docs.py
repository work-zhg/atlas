from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from ..i18n import t
from ..query import StructuredQuery
from .model import CHART_TYPES

__all__ = ["ChartDoc", "DashboardDoc", "FilterDoc"]


class ChartDoc(BaseModel):
    chart_uuid: UUID | None = None
    title: str = ""
    query: StructuredQuery
    view: dict[str, Any]
    width: int = Field(default=6, ge=1, le=12)
    height: int = Field(default=270, ge=60, le=2000)
    card_style: dict[str, Any] | None = None

    @field_validator("view")
    @classmethod
    def _type(cls, v: dict[str, Any]) -> dict[str, Any]:
        if v.get("type") not in CHART_TYPES:
            raise ValueError(t("chart.badType", types=sorted(CHART_TYPES)))
        return v


class FilterDoc(BaseModel):
    filter_uuid: UUID | None = None
    kind: Literal["time", "dimension"]
    title: str
    field_code: str | None = None
    props: dict[str, Any] = Field(default_factory=dict)
    links: dict[str, str | None] = Field(default_factory=dict)


class DashboardDoc(BaseModel):
    name: str
    description: str | None = None
    group: str | None = None
    style: dict[str, Any] = Field(default_factory=dict)
    charts: list[ChartDoc] = Field(default_factory=list)
    filters: list[FilterDoc] = Field(default_factory=list)
