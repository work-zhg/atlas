from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_servicekit import JSONType, JSONTypeNullable, UTCDateTime, UUIDType
from sqlalchemy import Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from ..errors import Invalid
from ..i18n import t

__all__ = ["Cell", "Metric", "QueryResult", "ResultColumn", "Row", "object_key"]

type Cell = str | float
type Row = dict[str, Cell]


@dataclass(frozen=True)
class ResultColumn:
    name: str
    numeric: bool


@dataclass(frozen=True)
class QueryResult:
    columns: list[ResultColumn]
    rows: list[Row]
    elapsed_ms: int

    def shape(self, dimensions: Sequence[str], value: str) -> list[Row]:
        found, wanted = {c.name for c in self.columns}, {*dimensions, value}
        if missing := sorted(wanted - found):
            raise Invalid("RESULT_SHAPE", t("result.missingColumns", missing=list(missing)))
        if extra := sorted(found - wanted):
            raise Invalid("RESULT_SHAPE", t("result.extraColumns", extra=list(extra)))
        seen: set[str] = set()
        for row in self.rows:
            key = object_key(dimensions, row)
            if key in seen:
                name = " / ".join(str(row[d]) for d in dimensions) or t("object.whole")
                raise Invalid("RESULT_SHAPE", t("result.manyRows", name=name))
            seen.add(key)
        return self.rows


def object_key(dimensions: Sequence[str], row: Mapping[str, Any]) -> str:
    return "\x1f".join(str(row.get(d) or "") for d in dimensions)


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
    elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    data_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    series: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows: Mapped[list[Row]] = mapped_column(JSONType, default=list, nullable=False)
