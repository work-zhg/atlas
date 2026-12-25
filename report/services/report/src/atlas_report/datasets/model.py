"""Dataset、DatasetField、Metric（c4-model/report/code-datasets.html；表 rp_dataset、
rp_dataset_field、rp_dataset_metric），以及给取数的只读定义 DatasetDef。

★ 一个数据集只对应本企业一个分析库里的一张表；数值字段只能经指标聚合后使用。
★ 指标库没有表：数据集是几句 PromQL（source = promql），字段是结果带的标签，加上采样时间。
★ 系统预置的（preset 有值）由部署装进来，页面上不能改、不能删。
★ 整个聚合一起存；版本号只在 rp_dataset 上（version_id_col，由代码显式加一）：口径变了取数的
  缓存键就换了。表结构核对的结果（缺了、多了的列）不动版本号——失效字段在取数核对时就挡下，
  不需要换缓存。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import TypedDict
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import Boolean, CheckConstraint, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..access import DatasetRef, Visibility
from ..db.base import Base, Timestamps, pk
from .expr import ExprError, FieldLike, MetricExpr
from .promql import PromExpr, Rollup

__all__ = [
    "ColumnSnapshot",
    "DataType",
    "Dataset",
    "DatasetDef",
    "DatasetField",
    "DatasetSource",
    "FieldDef",
    "FieldKind",
    "Metric",
    "MetricDef",
    "TimeGrain",
    "kind_of",
]


class DatasetSource(StrEnum):
    """数从哪来，决定指标怎么写、怎么查。"""

    TABLE = "table"
    PROMQL = "promql"


class FieldKind(StrEnum):
    #: 按日 / 周 / 月 / 季 / 年分组；看板的时间筛选作用在它上面
    TIME = "time"
    #: 分组、筛选、分颜色
    DIMENSION = "dimension"
    #: 不能直接出图，只能经指标聚合
    NUMBER = "number"


class TimeGrain(StrEnum):
    """数据按什么粒度更新：决定看板的时间筛选给按日、按月，还是到分钟的范围。"""

    #: 指标库的：选到分钟，画图时一格多宽按范围自动定
    MINUTE = "minute"
    DAY = "day"
    MONTH = "month"


class DataType(StrEnum):
    """指标是什么数，只决定图表里的默认格式（显示格式在图表里配）。"""

    INTEGER = "integer"
    DECIMAL = "decimal"
    PERCENT = "percent"
    #: 字节数，显示成 KB、MB、GB
    BYTES = "bytes"


def kind_of(db_type: str) -> FieldKind:
    """按库里的类型预填字段类型：日期类是时间、数字类是数值，其余是维度。"""
    t = db_type.lower()
    if t.startswith(("date", "timestamp")) or t in ("datetime", "datev2", "datetimev2"):
        return FieldKind.TIME
    if any(k in t for k in ("int", "numeric", "decimal", "double", "float", "real", "money")):
        return FieldKind.NUMBER
    return FieldKind.DIMENSION


class ColumnSnapshot(TypedDict):
    """上一次核对时表里的一列。"""

    name: str
    db_type: str
    comment: str


class Dataset(TenantOwned, Timestamps, Base):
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
    )

    id: Mapped[int] = pk()
    dataset_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    #: 所属分析库（分析库领域 rp_connection.conn_uuid）
    conn_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: table 从一张表建 / promql 从指标库建
    source: Mapped[str] = mapped_column(
        String(16), nullable=False, default=DatasetSource.TABLE.value, server_default="table"
    )
    #: 系统预置的编码；企业自己建的为空
    preset: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: 指标库没有表：存空串
    table_name: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: public / private；新建默认私有；private 的才在用户中心有数据对象（id = dataset_uuid）
    visibility: Mapped[str] = mapped_column(Text, nullable=False, default=Visibility.PRIVATE.value)
    time_field: Mapped[str | None] = mapped_column(Text, nullable=True)
    time_grain: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 建数据集（或加入新列）时记下的表结构：[{name, db_type, comment}]
    schema_snapshot: Mapped[list[ColumnSnapshot]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    #: 库里找不到的列（字段已变）
    schema_missing: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    #: 库里新出现、还没加入的列
    schema_added: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    #: 管理员选了「忽略」的列
    schema_ignored: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    schema_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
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

    __mapper_args__ = {  # noqa: RUF012 —— SQLAlchemy 规定的名字
        "version_id_col": row_version,
        "version_id_generator": False,
    }

    def touch(self) -> None:
        """口径或设置变了：版本号加一（保存时比对旧版本）。"""
        self.row_version = (self.row_version or 0) + 1

    def field(self, code: str) -> DatasetField | None:
        return next((f for f in self.fields if f.code == code), None)

    def metric(self, metric_uuid: UUID) -> Metric | None:
        return next((m for m in self.metrics if m.metric_uuid == metric_uuid), None)

    @property
    def from_promql(self) -> bool:
        return self.source == DatasetSource.PROMQL.value

    def ref(self) -> DatasetRef:
        return DatasetRef(self.dataset_uuid, self.name, Visibility(self.visibility))


class DatasetField(TenantOwned, Timestamps, Base):
    __tablename__ = "rp_dataset_field"
    __table_args__ = (
        Index("uk_rp_dataset_field", "dataset_uuid", "code", unique=True),
        CheckConstraint("kind IN ('time','dimension','number')", name="kind_enum"),
    )

    id: Mapped[int] = pk()
    dataset_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 库里的列名
    code: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    #: 隐藏：不能直接出图，能在指标里用
    hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    #: 按另一个字段排序（阶段按阶段序号）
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
    #: 图表按它引用指标
    metric_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    dataset_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    data_type: Mapped[str] = mapped_column(Text, nullable=False)
    #: 表达式文本，字段写编码（列名 expr）；指标库的是一句 PromQL
    expr_text: Mapped[str] = mapped_column("expr", Text, nullable=False)
    #: 只有 PromQL 的指标有：几条线、几个采样怎么合成一个数
    rollup: Mapped[str | None] = mapped_column(String(8), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    def expr(self, fields: Sequence[FieldLike]) -> MetricExpr | PromExpr:
        """解析成语法树；字段已删、写法不对抛 ExprError。"""
        if self.rollup is not None:
            return PromExpr.parse(self.expr_text, Rollup(self.rollup))
        return MetricExpr.parse(self.expr_text, fields)


# ── 给取数、看板的只读定义（带版本）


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
    description: str | None
    #: 解析不了（比如用到的字段被改成了维度）时为空，error 写原因
    expr: MetricExpr | PromExpr | None
    error: str | None = None


@dataclass(frozen=True)
class DatasetDef:
    dataset_uuid: UUID
    conn_uuid: UUID
    source: DatasetSource
    table: str
    name: str
    visibility: Visibility
    version: int
    time_field: str | None
    time_grain: TimeGrain | None
    fields: dict[str, FieldDef]
    metrics: dict[UUID, MetricDef]
    #: 库里找不到的列
    missing: frozenset[str]

    def ref(self) -> DatasetRef:
        return DatasetRef(self.dataset_uuid, self.name, self.visibility)

    def label(self, code: str) -> str:
        f = self.fields.get(code)
        return f.label if f else code

    @classmethod
    def of(cls, ds: Dataset) -> DatasetDef:
        fields = {
            f.code: FieldDef(f.code, f.label, FieldKind(f.kind), f.hidden, f.order_by, f.db_type)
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
                m.metric_uuid, m.name, DataType(m.data_type), m.description, expr, error
            )
        return cls(
            dataset_uuid=ds.dataset_uuid,
            conn_uuid=ds.conn_uuid,
            source=DatasetSource(ds.source),
            table=ds.table_name,
            name=ds.name,
            visibility=Visibility(ds.visibility),
            version=ds.row_version,
            time_field=ds.time_field,
            time_grain=TimeGrain(ds.time_grain) if ds.time_grain else None,
            fields=fields,
            metrics=metrics,
            missing=frozenset(ds.schema_missing or ()),
        )
