"""TableLayout：表怎么摆（c4-model/dataplatform/code-warehouse.html）。

分块   按业务日期，一天一块；「整表一块」的表只有一块
排序   企业编号打头：查一个企业时跳过别家的行，关闭企业时也按它删
重复   允许：同步可能写重，要在发布前查出来；按主键合并的话重复行会被悄悄合成一行
分桶   随机，交给 StarRocks 自动定：按企业分桶的话，一个大企业会把一个桶撑得特别大
"""

from __future__ import annotations

from typing import ClassVar

from .client import literal
from .model import Span, TableSpec, identifier

__all__ = ["TableLayout"]


class TableLayout:
    SORT_KEY: ClassVar[str] = "tenant_uuid"

    @classmethod
    def create_sql(cls, table: TableSpec) -> str:
        # 排序键要是最前面的几列
        ordered = sorted(table.columns, key=lambda c: c.name != cls.SORT_KEY)
        if ordered[0].name != cls.SORT_KEY:
            raise ValueError(f"{table.name} 没有 {cls.SORT_KEY}，不能建进分析库")
        # 除了分块的那一列都允许为空：空的主键、企业编号要进得来，才能在发布前查出来并说清楚有几行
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
