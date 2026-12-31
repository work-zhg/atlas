from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import Boolean, CheckConstraint, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..access import DatasetRef, Visibility
from ..db.base import Base, Timestamps, pk
from ..naming import PRESETS
from ..sources import Language, Origin
from .expr import ExprError, FieldLike, MetricExpr
from .promql import PromExpr, Rollup

__all__ = [
    "DataType",
    "Dataset",
    "DatasetDef",
    "DatasetField",
    "FieldDef",
    "FieldKind",
    "Metric",
    "MetricDef",
    "TimeGrain",
    "kind_of",
]


class FieldKind(StrEnum):
    TIME = "time"
    DIMENSION = "dimension"
    NUMBER = "number"


class TimeGrain(StrEnum):
    """数据按什么粒度更新：决定看板的时间筛选给按日、按月，还是到分钟的范围。"""

    MINUTE = "minute"
    DAY = "day"
    MONTH = "month"


class DataType(StrEnum):
    """指标是什么数，只决定图表里的默认格式（显示格式在图表里配）。"""

    INTEGER = "integer"
    DECIMAL = "decimal"
    PERCENT = "percent"
    BYTES = "bytes"


_NUMBER = re.compile(
    r"((tiny|small|medium|big|large)?int(eger|[0-9]+)?|numeric|decimal\w*|double|float[48]?|real"
    r"|money|number|(small|big)?serial)\b"
)
_TIME = re.compile(r"(date(time)?(v2)?|timestamp\w*)\b")


def kind_of(db_type: str) -> FieldKind:
    said = db_type.lower()
    if _TIME.match(said):
        return FieldKind.TIME
    return FieldKind.NUMBER if _NUMBER.match(said) else FieldKind.DIMENSION


class _OldVersionColumns:
    table_name: Mapped[str] = mapped_column(Text, nullable=False, default="")
    schema_snapshot: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    schema_missing: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    schema_added: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    schema_ignored: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    schema_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class Dataset(TenantOwned, Timestamps, _OldVersionColumns, Base):
    __tablename__ = "rp_dataset"
    __table_args__ = (
        Index("uk_rp_dataset_name", "tenant_uuid", "name", unique=True),
        Index("ix_rp_dataset_checked", "schema_checked_at"),
        Index("ix_rp_dataset_conn", "conn_uuid"),
        CheckConstraint("visibility IN ('public','private')", name="visibility_enum"),
        Index("uk_rp_dataset_preset", "tenant_uuid", "preset", unique=True),
        CheckConstraint(
            "time_grain IS NULL OR time_grain IN ('minute','day','month')", name="grain_enum"
        ),
        CheckConstraint("source IN ('table','promql')", name="source_enum"),
        CheckConstraint("origin IN ('view','own','metrics')", name="origin_enum"),
    )

    id: Mapped[int] = pk()
    dataset_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    origin: Mapped[str] = mapped_column(
        String(16), nullable=False, default=Origin.OWN.value, server_default="own"
    )
    conn_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    lang: Mapped[str] = mapped_column(
        "source", String(16), nullable=False, default=Language.SQL.value, server_default="table"
    )
    query_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    views: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    preset: Mapped[str | None] = mapped_column(String(64), nullable=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    visibility: Mapped[str] = mapped_column(Text, nullable=False, default=Visibility.PRIVATE.value)
    time_field: Mapped[str | None] = mapped_column(Text, nullable=True)
    time_grain: Mapped[str | None] = mapped_column(Text, nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[str] = mapped_column(Text, nullable=False)

    fields: Mapped[list[DatasetField]] = relationship(
        primaryjoin="Dataset.dataset_uuid == foreign(DatasetField.dataset_uuid)",
        order_by="DatasetField.position",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    metrics: Mapped[list[Metric]] = relationship(
        primaryjoin="Dataset.dataset_uuid == foreign(Metric.dataset_uuid)",
        order_by="Metric.position",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    __mapper_args__ = {  # noqa: RUF012
        "version_id_col": row_version,
        "version_id_generator": False,
    }

    def touch(self) -> None:
        self.row_version = (self.row_version or 0) + 1

    def field(self, code: str) -> DatasetField | None:
        return next((f for f in self.fields if f.code == code), None)

    def metric(self, metric_uuid: UUID) -> Metric | None:
        return next((m for m in self.metrics if m.metric_uuid == metric_uuid), None)

    @property
    def shown(self) -> str:
        return PRESETS.shown(self.name, self.preset)

    @property
    def from_promql(self) -> bool:
        return self.lang == Language.PROMQL.value

    @property
    def sql(self) -> str:
        if self.from_promql:
            return ""
        return self.query_text or f"SELECT * FROM {self.table_name}"

    def ref(self) -> DatasetRef:
        return DatasetRef(self.dataset_uuid, self.shown, Visibility(self.visibility))


class DatasetField(TenantOwned, Timestamps, Base):
    __tablename__ = "rp_dataset_field"
    __table_args__ = (
        Index("uk_rp_dataset_field", "dataset_uuid", "code", unique=True),
        CheckConstraint("kind IN ('time','dimension','number')", name="kind_enum"),
    )

    id: Mapped[int] = pk()
    dataset_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    order_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    db_type: Mapped[str] = mapped_column(Text, nullable=False, default="")
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Metric(TenantOwned, Timestamps, Base):
    __tablename__ = "rp_dataset_metric"
    __table_args__ = (
        Index("uk_rp_dataset_metric_name", "dataset_uuid", "name", unique=True),
        CheckConstraint("data_type IN ('integer','decimal','percent','bytes')", name="type_enum"),
        CheckConstraint("rollup IS NULL OR rollup IN ('max','avg','sum')", name="rollup_enum"),
    )

    id: Mapped[int] = pk()
    metric_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    dataset_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    data_type: Mapped[str] = mapped_column(Text, nullable=False)
    expr_text: Mapped[str] = mapped_column("expr", Text, nullable=False)
    unit: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    rollup: Mapped[str | None] = mapped_column(String(8), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    def expr(self, fields: Sequence[FieldLike]) -> MetricExpr | PromExpr:
        if self.rollup is not None:
            return PromExpr.parse(self.expr_text, Rollup(self.rollup))
        return MetricExpr.parse(self.expr_text, fields)


@dataclass(frozen=True)
class FieldDef:
    code: str
    label: str
    kind: FieldKind
    hidden: bool
    order_by: str | None
    db_type: str


@dataclass(frozen=True)
class MetricDef:
    metric_uuid: UUID
    name: str
    data_type: DataType
    unit: str
    description: str | None
    expr: MetricExpr | PromExpr | None
    error: str | None = None


@dataclass(frozen=True)
class DatasetDef:
    dataset_uuid: UUID
    origin: Origin
    lang: Language
    conn_uuid: UUID | None
    sql: str
    views: tuple[str, ...]
    name: str
    visibility: Visibility
    version: int
    time_field: str | None
    time_grain: TimeGrain | None
    fields: dict[str, FieldDef]
    metrics: dict[UUID, MetricDef]

    def ref(self) -> DatasetRef:
        return DatasetRef(self.dataset_uuid, self.name, self.visibility)

    def label(self, code: str) -> str:
        f = self.fields.get(code)
        return f.label if f else code

    @classmethod
    def of(cls, ds: Dataset) -> DatasetDef:
        fields = {
            f.code: FieldDef(
                f.code,
                PRESETS.shown(f.label, ds.preset),
                FieldKind(f.kind),
                f.hidden,
                f.order_by,
                f.db_type,
            )
            for f in ds.fields
        }
        metrics: dict[UUID, MetricDef] = {}
        for m in ds.metrics:
            try:
                expr: MetricExpr | PromExpr | None = m.expr(list(fields.values()))
                error = None
            except ExprError as exc:
                expr, error = None, exc.message
            metrics[m.metric_uuid] = MetricDef(
                m.metric_uuid,
                PRESETS.shown(m.name, ds.preset),
                DataType(m.data_type),
                m.unit,
                PRESETS.shown(m.description, ds.preset),
                expr,
                error,
            )
        return cls(
            dataset_uuid=ds.dataset_uuid,
            origin=Origin(ds.origin),
            lang=Language(ds.lang),
            conn_uuid=ds.conn_uuid,
            sql=ds.sql,
            views=tuple(ds.views or ()),
            name=ds.shown,
            visibility=Visibility(ds.visibility),
            version=ds.row_version,
            time_field=ds.time_field,
            time_grain=TimeGrain(ds.time_grain) if ds.time_grain else None,
            fields=fields,
            metrics=metrics,
        )
