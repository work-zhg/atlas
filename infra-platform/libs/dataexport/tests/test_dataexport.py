"""导出清单库：声明不合规当场报错；建视图、写说明、写清单；检查能发现对不上的地方。

不连数据库：库是替身（FakeDatabase），看发出去的语句和次序；语句在真库上能不能执行由迁移那一步管。
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

import pytest
from atlas_dataexport import (
    ExportColumn,
    ExportView,
    OnMissing,
    ReadMode,
    check,
    column_comment,
    drop,
    publish,
    run_migrations,
    split_comment,
)

CALLS = ExportView(
    name="call",
    title="调用记录",
    description="一次调用一行",
    source="t_call",
    primary_key=("call_uuid",),
    read_mode=ReadMode.APPEND,
    time_column="started_at",
    on_missing=OnMissing.KEEP,
    columns=(
        ExportColumn("tenant_uuid", "企业编号"),
        ExportColumn("call_uuid", "调用编号"),
        ExportColumn("started_at", "开始时间"),
        ExportColumn("cost", "费用", unit="元", expr="price * 2"),
    ),
)


class FakeDatabase:
    """库的替身，也当连接用：记下 export 里有哪些视图、列、说明，照着回答查询。"""

    def __init__(self) -> None:
        self.views: dict[str, dict[str, str]] = {}
        self.comments: dict[str, str] = {}
        self.manifest: list[tuple[str | None, ...]] = []
        #: 改过库的语句
        self.changes: list[str] = []

    def exec_driver_sql(self, sql: str) -> _Rows:
        if m := re.match(r"SELECT view_name FROM export\.manifest$", sql):
            return _Rows([(r[0],) for r in self.manifest])
        if m := re.match(r'SELECT \* FROM export\."(\w+)" LIMIT 0$', sql):
            assert m[1] in self.views
            return _Rows([])
        self.changes.append(sql)
        if m := re.match(r'CREATE VIEW export\."?(\w+)"? AS SELECT (.*) FROM ', sql, re.S):
            name, columns = m.groups()
            if name == "manifest":
                self.manifest = [
                    tuple(None if v == "NULL::text" else v[1:-1] for v in row.split(", "))
                    for row in re.findall(r"[(,] ?\(([^()]*)\)", sql[sql.index("VALUES ") :])
                ] or [self._only_row(sql)]
                names = re.search(r"AS m\((.*)\)$", sql)[1].split(", ")  # type: ignore[index]
            else:
                names = re.findall(r'AS "(\w+)"', columns)
            self.views[name] = dict.fromkeys(names, "")
        elif m := re.match(r"COMMENT ON VIEW export\.\"?(\w+)\"? IS '(.*)'$", sql):
            self.comments[m[1]] = m[2]
        elif m := re.match(r"COMMENT ON COLUMN export\.\"(\w+)\"\.\"(\w+)\" IS '(.*)'$", sql):
            self.views[m[1]][m[2]] = m[3]
        elif m := re.match(r'DROP VIEW IF EXISTS export\."(\w+)"$', sql):
            self.views.pop(m[1], None)
            self.comments.pop(m[1], None)
        elif not sql.startswith(("CREATE SCHEMA IF NOT EXISTS", "ALTER TABLE")):
            raise NotImplementedError(sql)
        return _Rows([])

    @staticmethod
    def _only_row(sql: str) -> tuple[str | None, ...]:
        inner = sql[sql.index("VALUES (") + len("VALUES (") : sql.index(")) AS m")]
        return tuple(None if v == "NULL::text" else v[1:-1] for v in inner.split(", "))

    def execute(self, statement: Any, params: dict[str, str]) -> _Rows:
        sql = str(statement)
        if "information_schema.views" in sql:
            return _Rows([(name,) for name in self.views])
        if "obj_description" in sql:
            return _Rows([(self.comments.get(params["m"].split(".")[1]),)])
        assert "pg_attribute" in sql
        return _Rows([(v, c, text) for v, cols in self.views.items() for c, text in cols.items()])


class _Rows(list[Any]):
    def scalars(self) -> list[Any]:
        return [r[0] for r in self]

    def scalar(self) -> Any:
        return self[0][0]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"columns": CALLS.columns[1:]}, "tenant_uuid"),
        ({"primary_key": ("nope",)}, "主键"),
        ({"time_column": None}, "time_column"),
        ({"read_mode": ReadMode.SNAPSHOT}, "time_column"),
        ({"columns": (*CALLS.columns, CALLS.columns[0])}, "重复"),
        ({"name": "Bad Name"}, "不合规"),
        ({"description": " "}, "说明"),
    ],
)
def test_bad_declarations_are_rejected(change: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        replace(CALLS, **change)


def test_comment_round_trip() -> None:
    assert column_comment("费用", "元") == "费用（元）"
    assert split_comment("费用（元）") == ("费用", "元")
    assert split_comment("企业编号") == ("企业编号", None)


def test_publish_writes_views_comments_and_manifest() -> None:
    db = FakeDatabase()
    assert publish(db, [CALLS]) is True
    # 声明没变：不重建；变了：整个换掉
    db.changes.clear()
    assert publish(db, [CALLS]) is False and db.changes == []
    free = replace(CALLS, columns=(*CALLS.columns[:3], replace(CALLS.columns[3], expr="0")))
    assert publish(db, [free]) is True
    assert publish(db, [CALLS]) is True
    assert dict(zip(db.views["manifest"], db.manifest[0], strict=True)) == {
        "view_name": "call",
        "title": "调用记录",
        "description": "一次调用一行",
        "primary_key": "call_uuid",
        "read_mode": "append",
        "time_column": "started_at",
        "on_missing": "keep",
    }
    assert check(db, [CALLS]) == []
    assert list(db.views["call"]) == ["tenant_uuid", "call_uuid", "started_at", "cost"]
    assert (
        'CREATE VIEW export."call" AS SELECT "tenant_uuid" AS "tenant_uuid",'
        ' "call_uuid" AS "call_uuid", "started_at" AS "started_at", price * 2 AS "cost" FROM t_call'
    ) in db.changes


def test_check_reports_drift() -> None:
    db = FakeDatabase()
    assert check(db, [CALLS]) == ["没有导出清单 export.manifest"]
    publish(db, [replace(CALLS, columns=CALLS.columns[:3])])
    problems = check(db, [CALLS])
    assert len(problems) == 1 and "cost" in problems[0]
    drop(db)
    assert db.views == {}


class _Alembic:
    """alembic 的 context 替身：版本从 start 走到 end，中间改一次被视图用到的列。"""

    def __init__(self, conn: FakeDatabase, start: str, end: str) -> None:
        self.conn, self.current, self.end = conn, start, end

    def get_head_revision(self) -> str:
        return "head"

    def get_revision_argument(self) -> str:
        return self.end

    def get_context(self) -> _Alembic:
        return self

    def get_current_revision(self) -> str:
        return self.current

    def run_migrations(self) -> None:
        if self.current != self.end:
            self.conn.exec_driver_sql("ALTER TABLE t_call ALTER price TYPE numeric(20,8)")
        self.current = self.end


def test_migrations_can_change_exported_columns() -> None:
    db = FakeDatabase()
    publish(db, [CALLS])
    # 没有迁移、声明没变：视图原样留着
    db.changes.clear()
    run_migrations(_Alembic(db, "head", "head"), db, [CALLS])
    assert db.changes == []
    # 有迁移：先撤后建，被视图用到的列能改
    run_migrations(_Alembic(db, "old", "head"), db, [CALLS])
    altered = next(i for i, s in enumerate(db.changes) if s.startswith("ALTER TABLE"))
    kinds = [s.split(" ")[0] for s in db.changes]
    assert set(kinds[:altered]) == {"DROP"} and "CREATE" in kinds[altered:]
    assert set(db.views) == {"call", "manifest"}
    # 回退到中间版本：不建
    run_migrations(_Alembic(db, "head", "old"), db, [CALLS])
    assert db.views == {}
