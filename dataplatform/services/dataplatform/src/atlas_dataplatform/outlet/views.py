from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from uuid import UUID

from ..catalog import TableInfo
from ..warehouse import ColumnSpec, ViewSpec, Zone
from ..warehouse.model import identifier

__all__ = ["ViewTemplate"]

_HIDDEN = "tenant_uuid"

_FRESHNESS = ViewSpec(
    name="data_freshness",
    comment="数据更新情况",
    columns=(
        ColumnSpec("table_name", "", "表名"),
        ColumnSpec("table_title", "", "表的中文名"),
        ColumnSpec("biz_date", "", "数据到哪一天"),
        ColumnSpec("released_at", "", "什么时候发布的（世界标准时间）"),
    ),
    select="SELECT `table_name`, `table_title`, `biz_date`, `released_at` "
    f"FROM `{Zone.MODELED.value}`.`data_freshness`",
)


class ViewTemplate:
    def __init__(self, tables: Sequence[TableInfo]) -> None:
        self.tables = sorted((t for t in tables if t.published), key=lambda t: t.code)

    def version(self) -> str:
        sample = [
            [v.name, v.comment, [[c.name, c.comment] for c in v.columns], v.select]
            for v in self.render(UUID(int=0))
        ]
        return hashlib.sha256(json.dumps(sample, ensure_ascii=False).encode()).hexdigest()[:16]

    def render(self, tenant_uuid: UUID) -> list[ViewSpec]:
        return [*(self._view(t, tenant_uuid) for t in self.tables), _FRESHNESS]

    @staticmethod
    def _view(table: TableInfo, tenant_uuid: UUID) -> ViewSpec:
        columns = tuple(c.spec() for c in table.columns if c.name != _HIDDEN)
        cols = ", ".join(f"`{identifier(c.name)}`" for c in columns)
        return ViewSpec(
            name=table.code,
            comment=table.title,
            columns=columns,
            select=f"SELECT {cols} FROM {table.spec().ref} WHERE `{_HIDDEN}` = '{tenant_uuid}'",
        )
