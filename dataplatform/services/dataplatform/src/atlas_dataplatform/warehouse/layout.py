from __future__ import annotations

from typing import ClassVar

from .client import literal
from .model import ColumnSpec, Span, TableSpec, Zone, identifier

__all__ = ["FRESHNESS_COLUMNS", "FRESHNESS_TABLE", "TableLayout"]

FRESHNESS_TABLE = "data_freshness"
FRESHNESS_COLUMNS = (
    ColumnSpec("table_name", "VARCHAR(128)", "表名"),
    ColumnSpec("table_title", "VARCHAR(512)", "表中文名"),
    ColumnSpec("biz_date", "DATE", "数据日期"),
    ColumnSpec("released_at", "DATETIME", "发布时间，世界标准时间"),
    ColumnSpec("data_until", "DATETIME", "数据截至，业务时区"),
    ColumnSpec("settled", "BOOLEAN", "是否对过账"),
)


class TableLayout:
    SORT_KEY: ClassVar[str] = "tenant_uuid"

    @classmethod
    def create_sql(cls, table: TableSpec) -> str:
        ordered = sorted(table.columns, key=lambda c: c.name != cls.SORT_KEY)
        if ordered[0].name != cls.SORT_KEY:
            raise ValueError(f"{table.name} 没有 {cls.SORT_KEY}，不能建进分析库")
        cols = ", ".join(
            f"`{identifier(c.name)}` {c.type} "
            f"{'NOT NULL' if c.name == table.date_column else 'NULL'} COMMENT {literal(c.comment)}"
            for c in ordered
        )
        blocks = (
            "(PARTITION `p_all` VALUES [('0001-01-01'), ('9999-12-31')))"
            if table.span is Span.WHOLE
            else "()"
        )
        return (
            f"CREATE TABLE IF NOT EXISTS {table.ref} ({cols}) "
            f"DUPLICATE KEY(`{cls.SORT_KEY}`) COMMENT {literal(table.comment)} "
            f"PARTITION BY RANGE(`{identifier(table.date_column)}`) {blocks} DISTRIBUTED BY RANDOM"
        )

    @staticmethod
    def freshness_sql() -> str:
        key, *rest = FRESHNESS_COLUMNS
        return (
            f"CREATE TABLE IF NOT EXISTS `{Zone.MODELED.value}`.`{FRESHNESS_TABLE}` "
            f"({_defined(key, 'NOT NULL')}, {', '.join(_defined(c, 'NULL') for c in rest)}) "
            f"PRIMARY KEY(`{key.name}`) COMMENT '数据更新情况' "
            f"DISTRIBUTED BY HASH(`{key.name}`) BUCKETS 1"
        )


def _defined(column: ColumnSpec, null: str) -> str:
    return f"`{identifier(column.name)}` {column.type} {null} COMMENT {literal(column.comment)}"
