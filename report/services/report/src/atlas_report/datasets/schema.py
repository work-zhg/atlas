"""SchemaSnapshot、SchemaDiff：数据集记着的表结构，和库里现在的比（c4-model/report/code-datasets.html）。

只标出来、不自动改：字段可能只是库里暂时改了名，该换成哪个指标只有人知道。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ..connections import ColumnInfo
from .model import ColumnSnapshot

__all__ = ["SchemaDiff", "SchemaSnapshot"]


@dataclass(frozen=True)
class SchemaDiff:
    #: 数据集里有、库里找不到的列（字段已变）
    missing: list[str]
    #: 库里新出现、数据集里没有、也没被忽略的列（提示加入或忽略）
    added: list[str]

    @property
    def changed(self) -> bool:
        return bool(self.missing or self.added)


@dataclass(frozen=True)
class SchemaSnapshot:
    """某一时刻的表结构：[{name, db_type, comment}]，原样存进 rp_dataset.schema_snapshot。"""

    columns: list[ColumnSnapshot]

    @classmethod
    def of(cls, columns: Sequence[ColumnInfo]) -> SchemaSnapshot:
        return cls([{"name": c.name, "db_type": c.db_type, "comment": c.comment} for c in columns])

    def with_column(self, column: ColumnInfo) -> SchemaSnapshot:
        """记下一列（已经有就换成新的）。"""
        rest = [c for c in self.columns if c["name"] != column.name]
        return SchemaSnapshot([*rest, *SchemaSnapshot.of([column]).columns])

    def diff(self, field_codes: Iterable[str], ignored: Iterable[str]) -> SchemaDiff:
        """库里现在的这份，和数据集在用的字段比；忽略过的列不再提示。"""
        now = [c["name"] for c in self.columns]
        have = set(now)
        codes = list(field_codes)
        known = set(codes) | set(ignored)
        return SchemaDiff(
            missing=[c for c in codes if c not in have],
            added=[c for c in now if c not in known],
        )
