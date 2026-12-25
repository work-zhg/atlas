"""Dashboard、Chart、BoardFilter、DashboardStar（c4-model/report/code-dashboards.html；
表 rp_dashboard、
rp_chart、rp_filter、rp_dashboard_star）。

★ 图表是看板的实体，不做图表库：改图只影响这一个看板，删看板就删掉它的图，
  「复制到其他看板」是拷一份。
★ 整个看板一起存，版本号只在 rp_dashboard 上（version_id_col，由代码显式加一）：两人同时编辑时
  后保存的收到冲突，不会悄悄覆盖。
★ 系统预置的（preset 有值）由部署装进来：人人能看，谁都不能改，要改就复制一份。
★ 看板不单独授权：只有草稿 / 已发布；每张图出不出数由取数按看的人对数据集的权限判断。
★ 图表存的是结构化查询（取数领域的 StructuredQuery）和画法，不存 SQL。
"""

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

__all__ = [
    "CHART_TYPES",
    "BoardFilter",
    "Chart",
    "Dashboard",
    "DashboardStar",
    "FilterKind",
    "Status",
]

#: 10 种统计图沿用 Atlas 图表工具（render_chart）的组件名，另加指标卡和表格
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
    #: 只有主人看得到
    DRAFT = "draft"
    #: 企业里所有人能打开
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
    #: 分组（销售、生产……）只是归类，不管权限
    group_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_uid: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default=Status.DRAFT.value)
    #: 画布背景、间距、卡片、标题样式
    style: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    #: 系统预置的编码；企业自己建的为空
    preset: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: 从哪个看板复制来（同表 dashboard_uuid，原看板可能已删）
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

    __mapper_args__ = {  # noqa: RUF012 —— SQLAlchemy 规定的名字
        "version_id_col": row_version,
        "version_id_generator": False,
    }

    def touch(self) -> None:
        self.row_version = (self.row_version or 0) + 1

    def visible_to(self, caller: Caller) -> bool:
        """已发布的企业里人人能打开；草稿只有主人。"""
        return self.status == Status.PUBLISHED.value or self.owner_uid == caller.operator_uid

    def editable_by(self, caller: Caller) -> bool:
        """主人、报表管理员能改（草稿只有主人看得到，也就只有主人能改）。系统预置的谁都不能改。"""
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
    #: 用的数据集（数据集领域 rp_dataset.dataset_uuid）；冗余出来好查影响面
    dataset_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    #: StructuredQuery：维度、指标（metric_uuid）、筛选、排序、条数
    query: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    #: ChartView：形式、每个位置放什么、显示选项、指标在这张图里的名字和格式、图例
    view: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: 占几栏（1–12）
    width: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=6)
    #: 图表区高度（像素）
    height: Mapped[int] = mapped_column(Integer, nullable=False, default=270)
    #: 覆盖看板样式：背景、标题字号颜色、是否显示标题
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
    #: 维度筛选按哪个字段编码自动关联；时间筛选为空（作用在每张图数据集的时间字段上）
    field_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 时间：grain（month / day / minute）、presets、allow_custom、default；
    #: 维度：mode（single / multi）、allow_all、options（只给其中几个，空 = 全部取值）、default
    props: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    #: 逐张改的关联：{chart_uuid: 字段编码 | null}；不在里面的按字段编码自动关联
    links: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class DashboardStar(TenantOwned, Timestamps, Base):
    __tablename__ = "rp_dashboard_star"
    __table_args__ = (Index("uk_rp_dashboard_star", "dashboard_uuid", "uid", unique=True),)

    id: Mapped[int] = pk()
    dashboard_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    uid: Mapped[str] = mapped_column(Text, nullable=False)
