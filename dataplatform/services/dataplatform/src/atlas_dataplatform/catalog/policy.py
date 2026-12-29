from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from atlas_base import joined

from ..i18n import t
from .model import Column

__all__ = ["ColumnPolicy", "SchemaChange", "warehouse_type"]

_NUMERIC = re.compile(r"^numeric\((\d+),(\d+)\)$")
_DECIMAL = re.compile(r"^DECIMAL\((\d+),(\d+)\)$")

_TYPES = {
    "uuid": "VARCHAR(36)",
    "text": "STRING",
    "character varying": "STRING",
    "boolean": "BOOLEAN",
    "smallint": "SMALLINT",
    "integer": "INT",
    "bigint": "BIGINT",
    "real": "DOUBLE",
    "double precision": "DOUBLE",
    "date": "DATE",
    "timestamp with time zone": "DATETIME",
    "timestamp without time zone": "DATETIME",
}
_WIDENING = (
    ("BOOLEAN",),
    ("SMALLINT", "INT", "BIGINT"),
    ("DOUBLE",),
    ("DATE", "DATETIME"),
    ("VARCHAR(36)", "STRING"),
)


def warehouse_type(source_type: str) -> str | None:
    m = _NUMERIC.match(source_type)
    if m:
        return f"DECIMAL({m[1]},{m[2]})" if int(m[1]) <= 38 else None
    return _TYPES.get(source_type.split("(", 1)[0].strip())


def _fits(new: str, old: str) -> bool:
    if new == old:
        return True
    a, b = _DECIMAL.match(new), _DECIMAL.match(old)
    if a and b:
        whole_new, whole_old = int(a[1]) - int(a[2]), int(b[1]) - int(b[2])
        return whole_new <= whole_old and int(a[2]) <= int(b[2])
    return any(new in f and old in f and f.index(new) <= f.index(old) for f in _WIDENING)


@dataclass(frozen=True)
class SchemaChange:
    added: tuple[Column, ...] = ()
    missing: tuple[str, ...] = ()
    misfit: tuple[tuple[str, str, str], ...] = ()

    @property
    def blocked(self) -> bool:
        return bool(self.missing or self.misfit)

    def describe(self) -> str:
        parts: list[str] = []
        if self.missing:
            parts.append(t("schema.missing", missing=list(self.missing)))
        parts += [
            t("schema.changed", name=name, old=old, new=new) for name, old, new in self.misfit
        ]
        if self.added:
            parts.append(t("schema.added", added=[c.name for c in self.added]))
        return joined(parts)


class ColumnPolicy:
    @staticmethod
    def judge(known: Sequence[Column], current: Sequence[Column]) -> SchemaChange:
        now = {c.name: c for c in current}
        old = {c.name: c for c in known}
        return SchemaChange(
            added=tuple(c for c in current if c.name not in old),
            missing=tuple(c.name for c in known if c.name not in now),
            misfit=tuple(
                (c.name, c.type, now[c.name].type)
                for c in known
                if c.name in now and not _fits(now[c.name].type, c.type)
            ),
        )
