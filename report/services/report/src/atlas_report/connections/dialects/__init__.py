"""各类分析库怎么连、怎么查：Driver（关系库是 Dialect）是加库类型的唯一扩展点。"""

from typing import Any

from ..model import DbKind
from .base import (
    GRAINS,
    ColumnInfo,
    DbError,
    DbErrorKind,
    DbSession,
    Dialect,
    Driver,
    Pool,
    Probe,
    Rows,
    SqlWriter,
    TableInfo,
    label_from_comment,
)
from .doris import DorisDialect
from .postgres import PostgresDialect
from .prometheus import PrometheusDriver, PromSession, Series
from .starrocks import StarRocksDialect

__all__ = [
    "GRAINS",
    "ColumnInfo",
    "DbError",
    "DbErrorKind",
    "DbSession",
    "Dialect",
    "DorisDialect",
    "Driver",
    "Pool",
    "PostgresDialect",
    "Probe",
    "PromSession",
    "PrometheusDriver",
    "Rows",
    "Series",
    "SqlWriter",
    "StarRocksDialect",
    "TableInfo",
    "default_drivers",
    "label_from_comment",
]


def default_drivers() -> dict[DbKind, Driver[Any]]:
    drivers: tuple[Driver[Any], ...] = (
        PostgresDialect(),
        DorisDialect(),
        StarRocksDialect(),
        PrometheusDriver(),
    )
    return {d.kind: d for d in drivers}
