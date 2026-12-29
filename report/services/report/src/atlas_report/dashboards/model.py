from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import CheckConstraint, Index, Integer, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..access import Caller
from ..db.base import Base, Timestamps, pk
from ..naming import PRESETS

__all__ = [
    "CHART_TYPES",
    "BoardFilter",
    "Chart",
    "Dashboard",
    "DashboardStar",
    "FilterKind",
    "Status",
]

CHART_TYPES = frozenset(
    {
        "Line",
        "Area",
        "Column",
        "Bar",
        "Pie",
        "Scatter",
        "DualAxes",
        "Funnel",
        "Radar",
        "Heatmap",
        "Kpi",
        "Table",
    }
)


class Status(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"


class FilterKind(StrEnum):
    TIME = "time"
    DIMENSION = "dimension"


class Dashboard(TenantOwned, Timestamps, Base):
    __tablename__ = "rp_dashboard"
    __table_args__ = (
        Index("ix_rp_dashboard_list", "tenant_uuid", "status", "group_name"),
        Index("uk_rp_dashboard_preset", "tenant_uuid", "preset", unique=True),
        CheckConstraint("status IN ('draft','published')", name="status_enum"),
    )

    id: Mapped[int] = pk()
    dashboard_uuid: Mapped[UUID] = mapped_column(
        UUIDType, unique=True, default=uuid7, nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    group_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_uid: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default=Status.DRAFT.value)
    style: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    preset: Mapped[str | None] = mapped_column(String(64), nullable=True)
    copied_from: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    charts: Mapped[list[Chart]] = relationship(
        primaryjoin="Dashboard.dashboard_uuid == foreign(Chart.dashboard_uuid)",
        order_by="Chart.position",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    filters: Mapped[list[BoardFilter]] = relationship(
        primaryjoin="Dashboard.dashboard_uuid == foreign(BoardFilter.dashboard_uuid)",
        order_by="BoardFilter.position",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    __mapper_args__ = {  # noqa: RUF012
        "version_id_col": row_version,
        "version_id_generator": False,
    }

    def touch(self) -> None:
        self.row_version = (self.row_version or 0) + 1

    def visible_to(self, caller: Caller) -> bool:
        return self.status == Status.PUBLISHED.value or self.owner_uid == caller.operator_uid

    @property
    def shown(self) -> str:
        return PRESETS.shown(self.name, self.preset)

    def editable_by(self, caller: Caller) -> bool:
        if self.preset is not None:
            return False
        if self.owner_uid == caller.operator_uid:
            return True
        return self.status == Status.PUBLISHED.value and caller.manager

    def chart(self, chart_uuid: UUID) -> Chart | None:
        return next((c for c in self.charts if c.chart_uuid == chart_uuid), None)


class Chart(TenantOwned, Timestamps, Base):
    __tablename__ = "rp_chart"
    __table_args__ = (
        Index("ix_rp_chart_dataset", "dataset_uuid"),
        Index("ix_rp_chart_dashboard", "dashboard_uuid"),
        CheckConstraint("width BETWEEN 1 AND 12", name="width_range"),
    )

    id: Mapped[int] = pk()
    chart_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    dashboard_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    dataset_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    query: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    view: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    width: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=6)
    height: Mapped[int] = mapped_column(Integer, nullable=False, default=270)
    card_style: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)


class BoardFilter(TenantOwned, Timestamps, Base):
    __tablename__ = "rp_filter"
    __table_args__ = (
        Index("ix_rp_filter_dashboard", "dashboard_uuid"),
        CheckConstraint("kind IN ('time','dimension')", name="kind_enum"),
    )

    id: Mapped[int] = pk()
    filter_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    dashboard_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    field_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    props: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    links: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class DashboardStar(TenantOwned, Timestamps, Base):
    __tablename__ = "rp_dashboard_star"
    __table_args__ = (Index("uk_rp_dashboard_star", "dashboard_uuid", "uid", unique=True),)

    id: Mapped[int] = pk()
    dashboard_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    uid: Mapped[str] = mapped_column(Text, nullable=False)
