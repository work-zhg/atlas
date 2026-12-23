"""目录的表：业务库、分析库的表和列、主题、任务、上下游。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from enum import StrEnum
from uuid import UUID

from atlas_base import uuid7
from atlas_dataexport import ReadMode, column_comment
from atlas_servicekit import UTCDateTime, UUIDType
from sqlalchemy import Boolean, Index, Integer, Text, Time
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from ..warehouse import ColumnSpec, Span, TableSpec, Zone

__all__ = [
    "Column",
    "DataSource",
    "Layer",
    "ReadMode",
    "SourceStatus",
    "TableColumn",
    "TableInfo",
    "Task",
    "TaskKind",
    "TaskUpstream",
    "Topic",
    "WarehouseTable",
]


class Layer(StrEnum):
    #: 原始：从导出视图读来的原样数据
    ODS = "ods"
    #: 维度：人、会话、智能体，各主题共用
    DIM = "dim"
    #: 明细：一件事一行，补全成人看得懂的
    DWD = "dwd"
    #: 汇总
    DWS = "dws"

    @property
    def zone(self) -> Zone:
        return Zone.RAW if self is Layer.ODS else Zone.MODELED


class TaskKind(StrEnum):
    SYNC = "sync"
    TRANSFORM = "transform"


class SourceStatus(StrEnum):
    OK = "ok"
    UNREACHABLE = "unreachable"
    AUTH_FAILED = "auth_failed"


# ───────────────────────────── 值对象：别的领域拿到的样子


@dataclass(frozen=True)
class Column:
    name: str
    #: StarRocks 类型
    type: str
    title: str
    unit: str | None = None

    def spec(self) -> ColumnSpec:
        return ColumnSpec(self.name, self.type, column_comment(self.title, self.unit))


@dataclass(frozen=True)
class TableInfo:
    table_uuid: UUID
    code: str
    layer: Layer
    title: str
    description: str
    published: bool
    span: Span
    date_column: str
    primary_key: tuple[str, ...]
    columns: tuple[Column, ...]
    #: 留几个月；None = 一直
    retention_months: int | None = None
    #: 快照：过了这么多天，每月只留最后一天；None = 不稀疏
    thin_after_days: int | None = None

    def spec(self) -> TableSpec:
        return TableSpec(
            zone=self.layer.zone,
            name=self.code,
            comment=self.title,
            columns=tuple(c.spec() for c in self.columns),
            date_column=self.date_column,
            span=self.span,
        )

    def undocumented(self) -> list[str]:
        """没有中文说明的地方。"""
        out = [] if self.title.strip() else [self.code]
        return out + [c.name for c in self.columns if not c.title.strip()]


# ───────────────────────────── 表


class DataSource(Timestamps, Base):
    __tablename__ = "dp_source"

    id: Mapped[int] = pk()
    source_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    #: modelgateway / usercenter / atlas
    code: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    #: 有备库时填备库
    host: Mapped[str] = mapped_column(Text, nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    database_name: Mapped[str] = mapped_column(Text, nullable=False)
    #: 只到导出视图的只读账号
    account: Mapped[str] = mapped_column(Text, nullable=False)
    password_kms: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default=SourceStatus.OK.value)
    status_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class Topic(Timestamps, Base):
    __tablename__ = "dp_topic"

    id: Mapped[int] = pk()
    topic_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    code: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    #: 最晚几点发布，按平台时区
    deadline: Mapped[time] = mapped_column(Time, nullable=False)


class WarehouseTable(Timestamps, Base):
    __tablename__ = "dp_table"

    id: Mapped[int] = pk()
    table_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    code: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    layer: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    span: Mapped[str] = mapped_column(Text, nullable=False, default=Span.DAILY.value)
    date_column: Mapped[str] = mapped_column(Text, nullable=False)
    primary_key: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    retention_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    thin_after_days: Mapped[int | None] = mapped_column(Integer, nullable=True)


class TableColumn(Timestamps, Base):
    __tablename__ = "dp_table_column"
    __table_args__ = (Index("uk_dp_table_column", "table_uuid", "name", unique=True),)

    id: Mapped[int] = pk()
    table_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str | None] = mapped_column(Text, nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class Task(Timestamps, Base):
    """产出一张表的任务，和表同名。

    同步记着读哪张视图、怎么读；加工的 SQL 以代码仓库为准，这里只存指纹。
    """

    __tablename__ = "dp_task"

    id: Mapped[int] = pk()
    task_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    code: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    table_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    topic_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    source_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    export_view: Mapped[str | None] = mapped_column(Text, nullable=True)
    read_mode: Mapped[str | None] = mapped_column(Text, nullable=True)
    time_column: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 加工用到的表名（从 SQL 里读出来的）；上游任务还没有时靠它知道缺哪张
    reads: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    #: 加工 SQL 的指纹：变了就提示要不要补算
    sql_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 清单或仓库里撤掉的置为 false
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaskUpstream(Timestamps, Base):
    __tablename__ = "dp_task_upstream"
    __table_args__ = (Index("uk_dp_task_upstream", "task_uuid", "upstream_task_uuid", unique=True),)

    id: Mapped[int] = pk()
    task_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    upstream_task_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
