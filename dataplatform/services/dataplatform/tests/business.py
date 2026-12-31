from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import asyncpg
from atlas_dataexport import SCHEMA, ExportView, OnMissing, ReadMode, column_comment
from atlas_dataexport import ExportColumn as C
from atlas_dataplatform.catalog import SourceSpec

TENANT = C("tenant_uuid", "企业编号")

VIEWS = (
    ExportView(
        "tenant", "企业", "企业叫什么。", "tenant",
        (TENANT, C("tenant_name", "企业"), C("opened_at", "开通时间")),
        ("tenant_uuid",), ReadMode.SNAPSHOT,
    ),
    ExportView(
        "model_call", "模型调用", "每调用一次模型一行。", "model_call",
        (
            TENANT, C("call_uuid", "调用编号"), C("started_at", "开始时间"),
            C("key_uuid", "密钥编号"), C("session_key", "会话编号"), C("model", "模型"),
            C("status", "结果"), C("error_category", "失败原因代码"),
            C("error_name", "失败原因", expr="error_category"),
            C("first_content_ms", "首字耗时", "毫秒"), C("duration_ms", "总耗时", "毫秒"),
            C("input_tokens", "输入 token", "个"), C("cache_write_tokens", "写入缓存", "个"),
            C("cache_hit_tokens", "命中缓存", "个"), C("output_tokens", "输出 token", "个"),
            C("cost", "费用", "元"),
        ),
        ("call_uuid",), ReadMode.APPEND, "started_at", OnMissing.KEEP,
    ),
    ExportView(
        "api_key", "调用密钥", "每把密钥是谁的。", "api_key",
        (TENANT, C("key_uuid", "密钥编号"), C("user_uuid", "人员编号"),
         C("client_type", "客户端类型"), C("client_code", "客户端编号")),
        ("key_uuid",), ReadMode.SNAPSHOT,
    ),
    ExportView(
        "thread", "会话", "会话是谁建的。", "thread",
        (TENANT, C("thread_uuid", "会话编号"), C("created_by_uuid", "建会话的人")),
        ("thread_uuid",), ReadMode.SNAPSHOT,
    ),
    ExportView(
        "agent", "智能体", "智能体叫什么。", "agent",
        (TENANT, C("agent_uuid", "智能体编号"), C("agent_name", "智能体")),
        ("agent_uuid",), ReadMode.SNAPSHOT,
    ),
    ExportView(
        "user", "人员", "人在哪个部门。", "person",
        (TENANT, C("user_uuid", "人员编号"), C("user_name", "姓名"),
         C("user_type", "人员类型"), C("dept_uuid", "部门编号")),
        ("user_uuid",), ReadMode.SNAPSHOT,
    ),
    ExportView(
        "dept", "部门", "部门叫什么。", "dept",
        (TENANT, C("dept_uuid", "部门编号"), C("dept_name", "部门")),
        ("dept_uuid",), ReadMode.SNAPSHOT,
    ),
)  # fmt: skip

type Row = dict[str, Any]

_UUID, _TEXT, _INT = "uuid", "text", "integer"
TABLES: dict[str, dict[str, str]] = {
    "tenant": {
        "tenant_uuid": _UUID, "tenant_name": _TEXT, "opened_at": "timestamp with time zone",
    },
    "model_call": {
        "tenant_uuid": _UUID, "call_uuid": _UUID, "started_at": "timestamp with time zone",
        "key_uuid": _UUID, "session_key": _TEXT, "model": "character varying(128)",
        "status": _TEXT, "error_category": _TEXT, "first_content_ms": _INT, "duration_ms": _INT,
        "input_tokens": _INT, "cache_write_tokens": _INT, "cache_hit_tokens": _INT,
        "output_tokens": _INT, "cost": "numeric(18,6)",
    },
    "api_key": {
        "tenant_uuid": _UUID, "key_uuid": _UUID, "user_uuid": _UUID, "client_type": _TEXT,
        "client_code": _TEXT, "secret": _TEXT,
    },
    "thread": {
        "tenant_uuid": _UUID, "thread_uuid": _UUID, "created_by_uuid": _UUID, "title": _TEXT,
    },
    "agent": {"tenant_uuid": _UUID, "agent_uuid": _UUID, "agent_name": _TEXT},
    "person": {
        "tenant_uuid": _UUID, "user_uuid": _UUID, "user_name": _TEXT, "user_type": _TEXT,
        "dept_uuid": _UUID, "phone": _TEXT,
    },
    "dept": {"tenant_uuid": _UUID, "dept_uuid": _UUID, "dept_name": _TEXT},
}  # fmt: skip
ACCOUNT, PASSWORD = "atlas_export_test", "reader-pw-1"

_QUERY = re.compile(
    rf'SELECT (?P<cols>.+) FROM {SCHEMA}\."(?P<view>\w+)"(?: AS v)? WHERE (?P<where>.+)'
)
_MARK = "COUNT(*) AS total, COALESCE(SUM(hashtextextended(v::text, 0)::numeric), 0)::text AS digest"
_DAY = re.compile(r"""^"(\w+)" >= '([^']+)' AND "(\w+)" < '([^']+)'(?: AND )?""")
_CLOSED = re.compile(r"^\(tenant_uuid IS NULL OR tenant_uuid NOT IN \(([^()]+)\)\)$")
_AS = re.compile(r'^(?P<expr>.+) AS "(?P<name>\w+)"$')


class Business:
    def __init__(self) -> None:
        self.tables: dict[str, list[Row]] = {name: [] for name in TABLES}
        self.views: dict[str, ExportView] = {}
        self.spec = SourceSpec(
            "modelgateway", "business.test", 5432, "modelgateway", ACCOUNT, PASSWORD
        )
        self.publish(VIEWS)

    def publish(self, views: tuple[ExportView, ...]) -> None:
        self.views = {v.name: v for v in views}

    def add(self, table: str, **values: Any) -> None:
        unknown = values.keys() - TABLES[table].keys()
        assert not unknown, f"{table} 没有列 {unknown}"
        self.tables[table].append(dict.fromkeys(TABLES[table]) | values)

    def call(self, at: datetime, **values: Any) -> None:
        row = {
            "model": "qwen", "status": "ok", "first_content_ms": 100, "duration_ms": 1000,
            "input_tokens": 10, "cache_write_tokens": 0, "cache_hit_tokens": 0,
            "output_tokens": 5, "cost": 0,
        } | values  # fmt: skip
        row["cost"] = Decimal(str(row["cost"]))
        self.add("model_call", started_at=at, **row)

    async def connect(self, **kw: Any) -> _Connection:
        if (kw["user"], kw["password"]) != (ACCOUNT, PASSWORD):
            raise asyncpg.InvalidPasswordError(f"password authentication failed for {kw['user']}")
        assert kw["server_settings"] == {"default_transaction_read_only": "on"}
        return _Connection(self)

    def select(self, sql: str) -> list[Row]:
        m = _QUERY.fullmatch(sql)
        if m is None:
            raise NotImplementedError(sql)
        view = self.views.get(m["view"])
        if view is None:
            raise asyncpg.UndefinedTableError(f'relation "{SCHEMA}.{m["view"]}" does not exist')
        keep = _where(m["where"])
        rows = [r for r in map(_exported(view), self.tables[view.source]) if keep(r)]
        if m["cols"] == "COUNT(*)":
            return [{"count": len(rows)}]
        if m["cols"] == _MARK:
            digest = sum(hash(tuple(sorted((k, str(v)) for k, v in r.items()))) for r in rows)
            return [{"total": len(rows), "digest": str(digest)}]
        cols = [_AS.fullmatch(c) for c in m["cols"].split(", ")]
        return [{c["name"]: _value(c["expr"], r) for c in cols if c} for r in rows]


def _exported(view: ExportView) -> Callable[[Row], Row]:
    def value(expr: str, row: Row) -> Any:
        literal = re.fullmatch(r"'(.*)'::text", expr)
        return literal[1] if literal else row[expr]

    return lambda row: {c.name: value(c.expr or c.name, row) for c in view.columns}


def _where(sql: str) -> Callable[[Row], bool]:
    tests: list[Callable[[Row], bool]] = []
    if day := _DAY.match(sql):
        column, start, same, end = day.groups()
        assert column == same
        first, last = datetime.fromisoformat(start), datetime.fromisoformat(end)
        tests.append(lambda r: first <= r[column] < last)
        sql = sql[day.end() :]
    if closed := _CLOSED.match(sql):
        gone = {UUID(t.strip(" '")) for t in closed[1].split(",")}
        tests.append(lambda r: r["tenant_uuid"] is None or r["tenant_uuid"] not in gone)
    elif sql not in ("", "TRUE"):
        raise NotImplementedError(sql)
    return lambda r: all(t(r) for t in tests)


def _value(expr: str, row: Row) -> Any:
    if m := re.fullmatch(r"DATE '(.+)'", expr):
        return date.fromisoformat(m[1])
    if m := re.fullmatch(r'\("(\w+)"::timestamptz AT TIME ZONE \'UTC\'\)', expr):
        at = row[m[1]]
        return at and at.astimezone(UTC).replace(tzinfo=None)
    if m := re.fullmatch(r'"(\w+)"(::text)?', expr):
        value = row[m[1]]
        return str(value) if m[2] and value is not None else value
    raise NotImplementedError(expr)


class _Connection:
    def __init__(self, business: Business) -> None:
        self._b = business

    async def fetch(self, sql: str, *params: Any) -> list[Row]:
        views = sorted(self._b.views.values(), key=lambda v: v.name)
        if sql == f"SELECT * FROM {SCHEMA}.manifest ORDER BY view_name":
            return [
                {
                    "view_name": v.name, "title": v.title, "description": v.description,
                    "primary_key": ",".join(v.primary_key), "read_mode": v.read_mode.value,
                    "time_column": v.time_column, "on_missing": v.on_missing.value,
                }
                for v in views
            ]  # fmt: skip
        if "FROM pg_class c" in sql:
            assert params == (SCHEMA,)
            return [
                {
                    "view": v.name,
                    "name": c.name,
                    "type": TABLES[v.source].get(c.expr or c.name, "text"),
                    "comment": column_comment(c.title, c.unit),
                }
                for v in views
                for c in v.columns
            ]
        raise NotImplementedError(sql)

    async def fetchrow(self, sql: str, *, timeout: float) -> Row:
        return self._b.select(sql)[0]

    async def fetchval(self, sql: str, *, timeout: float) -> int:
        return self._b.select(sql)[0]["count"]

    async def close(self, timeout: float) -> None: ...
