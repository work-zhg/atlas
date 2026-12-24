#!/usr/bin/env python3
"""C4 图和代码对得上吗，进 CI。

    uv run python scripts/check_c4.py            # 对不上就列出来、退出码 1

比对 c4-model/ 里每张图的表结构和代码里的 SQLAlchemy 模型：
    表      代码里有的表都要画；图上的表代码里要有
    列      名字、类型（写数据库里的类型，如 uuid、varchar(64)、timestamptz）、能不能为空
    索引    图上画的，代码里要有（逻辑主键、企业这些单列索引图上可以不画）

图上还没做的表，在这张表上写 "planned": true，不比对；做完了要去掉。
"""

from __future__ import annotations

import importlib
import json
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Column, MetaData, Table, UniqueConstraint
from sqlalchemy.dialects import postgresql

ROOT = Path(__file__).resolve().parent.parent
DIAGRAMS = ROOT / "c4-model"

_MODEL = re.compile(r'<script[^>]*id="c4-model"[^>]*>\n(.*?)\n</script>', re.S)
#: 声明了表的源码：ORM 模型，或者直接写的 Table(...)
_DECLARES = re.compile(r"^    __tablename__ = |= (?:sa\.)?Table\($", re.M)
#: PostgreSQL 里的通用叫法
_SHORT = {
    "timestamp with time zone": "timestamptz",
    "time without time zone": "time",
    "float": "double precision",
}
_POSTGRES = postgresql.dialect()  # type: ignore[no-untyped-call]


@dataclass(frozen=True)
class Drawn:
    """图上的一张表。"""

    diagram: str
    name: str
    columns: dict[str, dict[str, Any]]
    indexes: list[dict[str, Any]]
    planned: bool


def drawn_tables() -> Iterator[Drawn]:
    for path in sorted(DIAGRAMS.rglob("*.html")):
        found = _MODEL.search(path.read_text(encoding="utf-8"))
        if found is None:
            continue
        for table in json.loads(found[1]).get("tables") or []:
            columns = {c["name"]: c for c in table["columns"]}
            yield Drawn(
                diagram=str(path.relative_to(ROOT)),
                name=table["name"],
                columns=columns,
                indexes=table.get("indexes") or [],
                planned=bool(table.get("planned")),
            )


def code_tables() -> dict[str, Table]:
    """各服务、各库的源码里声明的表。"""
    out: dict[str, Table] = {}
    for path in sorted(ROOT.glob("*/**/src/**/*.py")):
        if ".venv" in path.parts or "node_modules" in path.parts:
            continue
        if "migrations" in path.parts or not _DECLARES.search(path.read_text(encoding="utf-8")):
            continue
        parts = path.with_suffix("").parts
        module = importlib.import_module(".".join(parts[parts.index("src") + 1 :]))
        for value in vars(module).values():
            metadata = value if isinstance(value, MetaData) else getattr(value, "metadata", None)
            if isinstance(metadata, MetaData):
                out |= metadata.tables
    return out


def type_name(column: Column[Any]) -> str:
    """数据库里的类型：uuid、varchar(64)、timestamptz、numeric(18,4)。"""
    name = column.type.compile(dialect=_POSTGRES).lower().replace(", ", ",")
    return _SHORT.get(name, name)


def index_columns(table: Table) -> set[tuple[tuple[str, ...], bool]]:
    """这张表的索引、唯一约束：(列, 是否唯一)。列只留名字，不管升降序。"""
    out = {
        (tuple(str(getattr(e, "name", None) or e).split()[0] for e in i.expressions), i.unique)
        for i in table.indexes
    }
    return out | {
        (tuple(c.name for c in u.columns), True)
        for u in table.constraints
        if isinstance(u, UniqueConstraint)
    }


def differences(drawn: Drawn, table: Table) -> Iterator[str]:
    actual = {c.name: c for c in table.columns}
    for name in drawn.columns.keys() - actual.keys():
        yield f"图上的列 {name}，代码里没有"
    for name in [c.name for c in table.columns if c.name not in drawn.columns]:
        yield f"代码里的列 {name}，图上没有"
    for name, column in drawn.columns.items():
        if name not in actual:
            continue
        if column["type"] != type_name(actual[name]):
            yield f"列 {name} 图上是 {column['type']}，代码里是 {type_name(actual[name])}"
        if bool(column.get("nullable")) != bool(actual[name].nullable):
            yield f"列 {name} {'可以' if actual[name].nullable else '不能'}为空，图上写反了"
    declared = index_columns(table)
    for index in drawn.indexes:
        columns = tuple(c.split()[0] for c in index["columns"])
        if (columns, bool(index.get("unique"))) not in declared:
            yield f"图上的索引 {index['name']}（{'、'.join(columns)}），代码里没有"


def main() -> int:
    code = code_tables()
    drawn = list(drawn_tables())
    problems: dict[str, list[str]] = {}
    for table in drawn:
        if table.planned:
            continue
        found = (
            [f"表 {table.name}：{d}" for d in differences(table, code[table.name])]
            if (table.name in code)
            else [f"表 {table.name}：代码里没有"]
        )
        problems.setdefault(table.diagram, []).extend(found)
    missing = sorted(code.keys() - {t.name for t in drawn})
    if missing:
        problems["（哪张图都没画）"] = [f"表 {name}" for name in missing]
    problems = {k: v for k, v in problems.items() if v}
    for where, found in problems.items():
        print(where)
        for line in found:
            print(f"    {line}")
    count = sum(map(len, problems.values()))
    print(f"{count} 处对不上" if count else f"图上的 {len(drawn)} 张表和代码一致")
    return 1 if count else 0


if __name__ == "__main__":
    sys.exit(main())
