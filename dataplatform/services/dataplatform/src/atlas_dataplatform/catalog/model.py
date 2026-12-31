from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_dataexport import ReadMode, column_comment
from atlas_dataviews import Every
from atlas_servicekit import JSONTypeNullable, SpokenText, UTCDateTime, UUIDType
from sqlalchemy import Boolean, Index, Integer, Text, Time
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from ..warehouse import ColumnSpec, Span, TableSpec, Zone

__all__ = [
    "CLOSED_NAME",
    "CLOSED_TENANT",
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


CLOSED_TENANT = "00000000-0000-0000-0000-000000000000"
CLOSED_NAME = "已关闭的企业"


class Layer(StrEnum):
    ODS = "ods"
    DIM = "dim"
    DWD = "dwd"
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


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    title: str
    unit: str | None = None
    english: str = ""
    english_unit: str = ""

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
    retention_months: int | None = None
    thin_after_days: int | None = None
    every: Every = Every.DAY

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
        out = [] if self.title.strip() else [self.code]
        return out + [c.name for c in self.columns if not c.title.strip()]


class DataSource(Timestamps, Base):
    __tablename__ = "dp_source"

    id: Mapped[int] = pk()
    source_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    code: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    host: Mapped[str] = mapped_column(Text, nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    database_name: Mapped[str] = mapped_column(Text, nullable=False)
    account: Mapped[str] = mapped_column(Text, nullable=False)
    password_kms: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default=SourceStatus.OK.value)
    status_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_reason_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("status_reason", "status_reason_text")
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class Topic(Timestamps, Base):
    __tablename__ = "dp_topic"

    id: Mapped[int] = pk()
    topic_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    code: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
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
    every: Mapped[str] = mapped_column(
        Text, nullable=False, default=Every.DAY.value, server_default=Every.DAY.value
    )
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
    reads: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    sql_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaskUpstream(Timestamps, Base):
    __tablename__ = "dp_task_upstream"
    __table_args__ = (Index("uk_dp_task_upstream", "task_uuid", "upstream_task_uuid", unique=True),)

    id: Mapped[int] = pk()
    task_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    upstream_task_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
