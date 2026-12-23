"""ColumnPolicy：导出视图的列变了怎么办。

    多了列                自动加上
    少了列、类型放不下    这张表的同步停下并报警

★ 少列不补空值：补空值会让费用、人数悄悄变成 0，报表上看不出是坏了。停下来，数据只是晚一天。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from .model import Column

__all__ = ["ColumnPolicy", "SchemaChange", "warehouse_type"]

_NUMERIC = re.compile(r"^numeric\((\d+),(\d+)\)$")
_DECIMAL = re.compile(r"^DECIMAL\((\d+),(\d+)\)$")

#: PostgreSQL 类型 → StarRocks 类型。没列出来的（json、数组、bytea）不收：多半装着内容，不该导出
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
    # 时刻一律按世界标准时间存
    "timestamp with time zone": "DATETIME",
    "timestamp without time zone": "DATETIME",
}
#: 从左到右越来越宽：新类型在旧类型左边（或相同）就放得下
_WIDENING = (
    ("BOOLEAN",),
    ("SMALLINT", "INT", "BIGINT"),
    ("DOUBLE",),
    ("DATE", "DATETIME"),
    ("VARCHAR(36)", "STRING"),
)


def warehouse_type(source_type: str) -> str | None:
    """format_type() 给出的类型名 → 分析库类型；不支持时返回 None。"""
    m = _NUMERIC.match(source_type)
    if m:
        return f"DECIMAL({m[1]},{m[2]})" if int(m[1]) <= 38 else None
    # character varying(128) 这类带长度的：分析库按字节算长度，统一用 STRING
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
    #: (列, 旧类型, 新类型)
    misfit: tuple[tuple[str, str, str], ...] = ()

    @property
    def blocked(self) -> bool:
        return bool(self.missing or self.misfit)

    def describe(self) -> str:
        parts = []
        if self.missing:
            parts.append(f"少了列 {', '.join(self.missing)}")
        parts += [f"列 {name} 从 {old} 变成 {new}，放不下" for name, old, new in self.misfit]
        if self.added:
            parts.append(f"多了列 {', '.join(c.name for c in self.added)}")
        return "；".join(parts)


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
