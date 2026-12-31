from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_dataviews import DataView

from ..connections import Connection

__all__ = ["Column", "Found", "Language", "Origin", "Place"]


class Origin(StrEnum):
    """数据从哪来：数据视图、企业自己的数据源、平台的监控指标。建好以后不能换。"""

    VIEW = "view"
    OWN = "own"
    METRICS = "metrics"


class Language(StrEnum):
    """拿什么查，决定指标怎么写。table 是 SQL，库里沿用老的写法。"""

    SQL = "table"
    PROMQL = "promql"


@dataclass(frozen=True)
class Place:
    origin: Origin
    conn: Connection | None = None

    @property
    def language(self) -> Language:
        if self.origin is Origin.METRICS or (self.conn is not None and not self.conn.sql):
            return Language.PROMQL
        return Language.SQL

    @property
    def conn_uuid(self) -> UUID | None:
        return self.conn.conn_uuid if self.conn is not None else None

    @property
    def source(self) -> Connection:
        assert self.conn is not None
        return self.conn


@dataclass(frozen=True)
class Column:
    name: str
    db_type: str
    title: str = ""
    unit: str = ""
    field: str = ""


@dataclass(frozen=True)
class Found:
    columns: Sequence[Column]
    rows: Sequence[tuple[Any, ...]]
    more: bool
    ms: int
    sent: str = ""
    until: datetime | None = None
    views: tuple[DataView, ...] = ()
