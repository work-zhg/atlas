"""导出视图的声明和模型对得上：来源的表、列都有，主键在源表里不会重复。

★ 视图真的建出来要连数据库，由迁移做（migrations/env.py），单元测试只对声明和模型。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

__all__ = ["problems"]

_KEYWORDS = {"case", "when", "then", "else", "end", "and", "or", "not", "is", "null", "in", "cast"}
_KEYWORDS |= {"as", "text", "coalesce", "nullif", "true", "false", "numeric", "date", "uuid"}


def _columns_used(expr: str) -> set[str]:
    bare = re.sub(r"'(?:[^']|'')*'", "", expr)
    return set(re.findall(r"[a-z_][a-z_0-9]*", bare)) - _KEYWORDS


def problems(views: Sequence[Any], metadata: Any) -> list[str]:
    """声明里和模型对不上的地方；空 = 全对。"""
    out = []
    for view in views:
        table = metadata.tables.get(view.source)
        if table is None:
            out.append(f"{view.name}：没有表 {view.source}")
            continue
        exprs = {c.name: c.expr or c.name for c in view.columns}
        for name, expr in exprs.items():
            missing = _columns_used(expr) - set(table.columns.keys())
            if missing:
                out.append(f"{view.name}.{name}：{view.source} 没有列 {sorted(missing)}")
        key = {exprs[name] for name in view.primary_key}
        unique = [{c.name for c in i.columns} for i in table.indexes if i.unique]
        unique += [{c.name for c in x.columns} for x in table.constraints if hasattr(x, "columns")]
        unique += [{c.name} for c in table.columns if c.unique]
        if not any(u and u <= key for u in unique):
            out.append(f"{view.name}：主键 {sorted(key)} 在 {view.source} 里可能重复")
    return out
