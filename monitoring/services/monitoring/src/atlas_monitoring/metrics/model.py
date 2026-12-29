from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_servicekit import JSONType, JSONTypeNullable, SpokenText, UTCDateTime, UUIDType
from sqlalchemy import Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from ..errors import Invalid
from ..i18n import t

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
    numeric: bool


@dataclass(frozen=True)
class QueryResult:
    columns: list[ResultColumn]
    rows: list[Row]
    elapsed_ms: int
    data_at: datetime | None = None


@dataclass(frozen=True)
class MetricSpec:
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
        found, wanted = {c.name for c in result.columns}, {*self.dimensions, *self.values}
        if missing := sorted(wanted - found):
            raise Invalid("RESULT_SHAPE", t("result.missingColumns", missing=list(missing)))
        if extra := sorted(found - wanted):
            raise Invalid("RESULT_SHAPE", t("result.extraColumns", extra=list(extra)))
        numeric = {c.name for c in result.columns if c.numeric}
        if words := [v for v in self.values if v not in numeric]:
            raise Invalid("RESULT_SHAPE", t("result.notNumber", words=list(words)))
        rows: list[Row] = []
        seen: set[str] = set()
        for row in result.rows:
            labels = {d: _word(row[d]) for d in self.dimensions}
            key = object_key(self.dimensions, labels)
            if key in seen:
                name = " / ".join(labels.values()) or t("object.whole")
                raise Invalid("RESULT_SHAPE", t("result.manyRows", name=name))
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
    return "\x1f".join(str(row.get(d) or "") for d in dimensions)


def metric_name(column: str) -> str:
    return f"biz_{column}"


def label_of(column: str) -> str:
    return f"d_{column}"


@dataclass(frozen=True)
class Snapshot:
    config_uuid: UUID
    name: str
    spec: MetricSpec
    ok_at: datetime | None
    failures: int
    rows: list[Row] = field(default_factory=list)

    def usable(self, now: datetime, stale_runs: int) -> bool:
        return self.ok_at is not None and now < self.ok_at + self.spec.every * (stale_runs + 1)


class Metric(Timestamps, Base):
    __tablename__ = "mon_metric"

    id: Mapped[int] = pk()
    config_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    spec: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    next_run_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True, nullable=False)
    running_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    ok_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("error", "error_text")
    elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    data_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    series: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows: Mapped[list[Row]] = mapped_column(JSONType, default=list, nullable=False)

    def snapshot(self) -> Snapshot:
        spec = MetricSpec.read(self.spec)
        return Snapshot(self.config_uuid, self.name, spec, self.ok_at, self.failures, self.rows)
