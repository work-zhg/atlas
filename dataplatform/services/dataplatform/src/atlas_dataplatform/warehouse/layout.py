from __future__ import annotations

from typing import ClassVar

from .client import literal
from .model import Span, TableSpec, identifier

__all__ = ["TableLayout"]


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
