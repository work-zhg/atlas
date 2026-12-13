"""SchemaSnapshot、SchemaDiff：数据集记着的表结构，和库里现在的比（c4-model/report/code-datasets.html）。

只标出来、不自动改：字段可能只是库里暂时改了名，该换成哪个指标只有人知道。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from ..connections import ColumnInfo

__all__ = ["SchemaDiff", "diff", "snapshot_of"]


@dataclass(frozen=True)
class SchemaDiff:
    #: 数据集里有、库里找不到的列（字段已变）
    missing: list[str]
    #: 库里新出现、数据集里没有、也没被忽略的列（提示加入或忽略）
    added: list[str]

    @property
    def changed(self) -> bool:
        return bool(self.missing or self.added)


def snapshot_of(columns: Sequence[ColumnInfo]) -> list[dict[str, Any]]:
    return [{"name": c.name, "db_type": c.db_type, "comment": c.comment} for c in columns]


def diff(
    current: Sequence[ColumnInfo], field_codes: Iterable[str], ignored: Iterable[str]
) -> SchemaDiff:
    now = [c.name for c in current]
    have = set(now)
    codes = list(field_codes)
    known = set(codes) | set(ignored)
    return SchemaDiff(
        missing=[c for c in codes if c not in have],
        added=[c for c in now if c not in known],
    )
