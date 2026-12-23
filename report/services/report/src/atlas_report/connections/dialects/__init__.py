"""各类分析库的方言：Dialect 是加库类型的唯一扩展点。"""

from ..model import DbKind
from .base import (
    GRAINS,
    ColumnInfo,
    DbError,
    DbErrorKind,
    DbSession,
    Dialect,
    Pool,
    Rows,
    SqlWriter,
    TableInfo,
    label_from_comment,
)
from .doris import DorisDialect
from .postgres import PostgresDialect
from .starrocks import StarRocksDialect

__all__ = [
    "GRAINS",
    "ColumnInfo",
    "DbError",
    "DbErrorKind",
    "DbSession",
    "Dialect",
    "DorisDialect",
    "Pool",
    "PostgresDialect",
    "Rows",
    "SqlWriter",
    "StarRocksDialect",
    "TableInfo",
    "default_dialects",
    "label_from_comment",
]


def default_dialects() -> dict[DbKind, Dialect]:
    return {d.kind: d for d in (PostgresDialect(), DorisDialect(), StarRocksDialect())}
