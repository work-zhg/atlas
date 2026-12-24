"""mon_metric：一条启用着的 SQL 告警配置，查数查到哪一步了、最近一次的结果。

★ 只有 SQL 的才有这一行：PromQL 由 Prometheus 自己算。启用时建，停用时删（release/service.py）。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_servicekit import JSONType, UTCDateTime, UUIDType
from sqlalchemy import Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from ..errors import Invalid

__all__ = [
    "Cell",
    "Metric",
    "MetricSpec",
    "QueryResult",
    "ResultColumn",
    "Row",
    "Source",
    "label_of",
    "metric_name",
    "object_key",
]

type Cell = str | float | None
type Row = dict[str, Cell]


class Source(StrEnum):
    SQL = "sql"
    PROMQL = "promql"


@dataclass(frozen=True)
class ResultColumn:
    name: str
    #: 每一行都是数字（或空）：页面先猜它是「值」，人可以改
    numeric: bool


@dataclass(frozen=True)
class QueryResult:
    columns: list[ResultColumn]
    rows: list[Row]
    elapsed_ms: int
    #: 数据到几点了；PromQL 没有这一项
    data_at: datetime | None = None


@dataclass(frozen=True)
class MetricSpec:
    """要跑的那一段 SQL，和每一列是什么。"""

    query: str
    dimensions: tuple[str, ...]
    values: tuple[str, ...]
    every_minutes: int

    def json(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "dimensions": list(self.dimensions),
            "values": list(self.values),
            "every_minutes": self.every_minutes,
        }

    @classmethod
    def read(cls, data: Mapping[str, Any]) -> MetricSpec:
        return cls(
            data["query"], tuple(data["dimensions"]), tuple(data["values"]), data["every_minutes"]
        )

    @property
    def every(self) -> timedelta:
        return timedelta(minutes=self.every_minutes)

    def shape(self, result: QueryResult) -> list[Row]:
        """核对查出来的每一列、每一行，返回能放上指标端口的行。不对就抛 RESULT_SHAPE。

        ★ 漏标一列，同一个对象会出来好几行，分不清谁是谁；所以列要一个不差。
        """
        found, wanted = {c.name for c in result.columns}, {*self.dimensions, *self.values}
        if missing := sorted(wanted - found):
            raise Invalid("RESULT_SHAPE", f"查询结果里没有这些列：{'、'.join(missing)}")
        if extra := sorted(found - wanted):
            raise Invalid("RESULT_SHAPE", f"这些列还没说明是维度还是值：{'、'.join(extra)}")
        numeric = {c.name for c in result.columns if c.numeric}
        if words := [v for v in self.values if v not in numeric]:
            raise Invalid("RESULT_SHAPE", f"「{'、'.join(words)}」不是数字，不能当值")
        rows: list[Row] = []
        seen: set[str] = set()
        for row in result.rows:
            labels = {d: _word(row[d]) for d in self.dimensions}
            key = object_key(self.dimensions, labels)
            if key in seen:
                name = " / ".join(labels.values()) or "全平台"
                raise Invalid("RESULT_SHAPE", f"「{name}」有好几行，查询里要按维度汇总成一行")
            seen.add(key)
            rows.append({**labels, **{v: row[v] for v in self.values}})
        return rows


def _word(cell: Cell) -> str:
    if cell is None:
        return ""
    if isinstance(cell, float) and cell.is_integer():
        return str(int(cell))
    return str(cell)


def object_key(dimensions: Sequence[str], row: Mapping[str, Any]) -> str:
    """一个对象（一种维度组合）的标识。用不会出现在正常文字里的分隔符，免得拼出一样的。"""
    return "\x1f".join(str(row.get(d) or "") for d in dimensions)


def metric_name(column: str) -> str:
    """SQL 的一个值在 Prometheus 里叫什么。前缀把业务指标和服务自己的分开。"""
    return f"biz_{column}"


def label_of(column: str) -> str:
    """SQL 的一个维度在 Prometheus 里叫什么。

    ★ 带前缀：列名是人随便起的，叫 service、instance 就会和 Prometheus 自己加的撞上，被它改名。
    """
    return f"d_{column}"


@dataclass(frozen=True)
class Snapshot:
    """最近一次跑成的结果。"""

    config_uuid: UUID
    name: str
    spec: MetricSpec
    ok_at: datetime | None
    failures: int
    rows: list[Row] = field(default_factory=list)

    def usable(self, now: datetime, stale_runs: int) -> bool:
        """还能不能拿来判断：没跑成时最多顶 stale_runs 次。

        ★ 只看时间，不数失败次数：平台自己停过一阵，恢复时一次失败都没有，数却已经旧了。
        """
        return self.ok_at is not None and now < self.ok_at + self.spec.every * (stale_runs + 1)


class Metric(Timestamps, Base):
    __tablename__ = "mon_metric"

    id: Mapped[int] = pk()
    config_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    #: 告警配置的名字：指标、日志里给人看
    name: Mapped[str] = mapped_column(Text, nullable=False)
    #: 跑的是哪一版：跑到一半发布了新的，旧结果不要
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    spec: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    next_run_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True, nullable=False)
    #: 谁领走了、最晚到几点算它死了；空 = 没有在跑
    running_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 最近一次跑成
    ok_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 连着几次没跑成，和最近一次的原因
    failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    data_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 占多少条时间序列：行数 × 值的个数
    series: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows: Mapped[list[Row]] = mapped_column(JSONType, default=list, nullable=False)

    def snapshot(self) -> Snapshot:
        spec = MetricSpec.read(self.spec)
        return Snapshot(self.config_uuid, self.name, spec, self.ok_at, self.failures, self.rows)
