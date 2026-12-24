"""C4 图和代码的比对：哪些算对不上（不连库，只看表的声明）。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import BigInteger, Column, DateTime, Index, MetaData, String, Table, Text, Uuid

SCRIPT = Path(__file__).resolve().parent.parent / "check_c4.py"
_spec = importlib.util.spec_from_file_location("check_c4", SCRIPT)
assert _spec is not None and _spec.loader is not None
check_c4 = importlib.util.module_from_spec(_spec)
sys.modules["check_c4"] = check_c4
_spec.loader.exec_module(check_c4)

TABLE = Table(
    "note",
    MetaData(),
    Column("id", BigInteger, primary_key=True),
    Column("note_uuid", Uuid, nullable=False),
    Column("title", String(64), nullable=False),
    Column("body", Text, nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index("ix_note_title", "title", "created_at"),
)

COLUMNS: list[dict[str, Any]] = [
    {"name": "id", "type": "bigint"},
    {"name": "note_uuid", "type": "uuid"},
    {"name": "title", "type": "varchar(64)"},
    {"name": "body", "type": "text", "nullable": True},
    {"name": "created_at", "type": "timestamptz"},
]


def found(columns: list[dict[str, Any]], indexes: list[dict[str, Any]] | None = None) -> list[str]:
    drawn = check_c4.Drawn("x.html", "note", {c["name"]: c for c in columns}, indexes or [], False)
    return list(check_c4.differences(drawn, TABLE))


def changed(name: str, **values: Any) -> list[dict[str, Any]]:
    return [{**c, **values} if c["name"] == name else c for c in COLUMNS]


def test_same_table_has_no_difference() -> None:
    index = {"name": "ix_note_title", "columns": ["title", "created_at DESC"]}
    assert found(COLUMNS, [index]) == []


def test_reports_columns_missing_on_either_side() -> None:
    renamed = [{**c, "name": "content"} if c["name"] == "body" else c for c in COLUMNS]
    assert found(renamed) == ["图上的列 content，代码里没有", "代码里的列 body，图上没有"]


def test_reports_type_and_nullability() -> None:
    assert found(changed("title", type="varchar(32)")) == [
        "列 title 图上是 varchar(32)，代码里是 varchar(64)"
    ]
    assert found(changed("title", nullable=True)) == ["列 title 不能为空，图上写反了"]


def test_reports_indexes_the_code_does_not_have() -> None:
    index = {"name": "uk_note_title", "columns": ["title"], "unique": True}
    assert found(COLUMNS, [index]) == ["图上的索引 uk_note_title（title），代码里没有"]


CODE = check_c4.Sources(
    {
        "notes/src/notes/service.py": {"notes", "service", "NoteService", "archive"},
        "notes/web/src/lib/client.ts": {"client", "request"},
    }
)


def element(name: str, source: str | None = None) -> list[str]:
    return list(check_c4.element_problems({"name": name, "source": source}, CODE))


def test_element_is_found_by_name_and_source() -> None:
    assert element("NoteService", "notes/service.py") == []
    assert element("NoteService · request") == []


def test_chinese_names_are_not_code() -> None:
    assert element("业务代码", "各服务") == []


def test_reports_a_class_the_code_does_not_have() -> None:
    assert element("NoteArchiver") == [
        "NoteArchiver 代码里没有：改成代码里的名字；还没做的 source 写「还没有实现…」"
    ]


def test_planned_mark_goes_away_once_built() -> None:
    assert element("NoteArchiver", "还没有实现（D21）") == []
    assert element("NoteService", "还没有实现（D21）") == [
        "NoteService 代码里已经有了，去掉「还没有实现」"
    ]


def test_source_names_the_file_that_defines_it() -> None:
    assert element("NoteService", "应用服务") == ["NoteService 的 source 没写在哪个文件：应用服务"]
    assert element("NoteService", "notes/old.py") == [
        "NoteService 的 source 写的 notes/old.py 不在了"
    ]
    assert element("NoteService", "lib/client.ts") == [
        "NoteService 不在 source 写的 lib/client.ts 里"
    ]


def test_names_defined_in_python_and_typescript() -> None:
    python = "class A:\n    async def run(self): ...\nLIMIT: int = 3\ntype Row = dict\n"
    assert {"A", "run", "LIMIT", "Row", "db.rows"} <= check_c4._names_in("x/db/rows.py", python)
    assert {"Card", "useCard"} <= check_c4._names_in(
        "web/card.tsx", "export interface Card {}\nexport function useCard() {}\n"
    )
