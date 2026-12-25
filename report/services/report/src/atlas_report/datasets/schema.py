from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ..connections import ColumnInfo
from .model import ColumnSnapshot

__all__ = ["SchemaDiff", "SchemaSnapshot"]


@dataclass(frozen=True)
class SchemaDiff:
    missing: list[str]
    added: list[str]

    @property
    def changed(self) -> bool:
        return bool(self.missing or self.added)


@dataclass(frozen=True)
class SchemaSnapshot:
    columns: list[ColumnSnapshot]

    @classmethod
    def of(cls, columns: Sequence[ColumnInfo]) -> SchemaSnapshot:
        return cls([{"name": c.name, "db_type": c.db_type, "comment": c.comment} for c in columns])

    def with_column(self, column: ColumnInfo) -> SchemaSnapshot:
        rest = [c for c in self.columns if c["name"] != column.name]
        return SchemaSnapshot([*rest, *SchemaSnapshot.of([column]).columns])

    def diff(self, field_codes: Iterable[str], ignored: Iterable[str]) -> SchemaDiff:
        now = [c["name"] for c in self.columns]
        have = set(now)
        codes = list(field_codes)
        known = set(codes) | set(ignored)
        return SchemaDiff(
            missing=[c for c in codes if c not in have],
            added=[c for c in now if c not in known],
        )
