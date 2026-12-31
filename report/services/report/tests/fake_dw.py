from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import asyncpg

__all__ = ["FakeWarehouse", "Table"]

type Row = dict[str, Any]

SCHEMA = "publish"


@dataclass
class Table:
    comment: str
    columns: list[tuple[str, str, str]]
    rows: list[Row] = field(default_factory=list)

    def drop_column(self, name: str) -> None:
        self.columns = [c for c in self.columns if c[0] != name]
        for row in self.rows:
            del row[name]

    def rename_column(self, old: str, new: str) -> None:
        self.columns = [(new if n == old else n, t, c) for n, t, c in self.columns]
        for row in self.rows:
            row[new] = row.pop(old)


class FakeWarehouse:
    def __init__(self, database: str, accounts: dict[str, tuple[str, bool]]) -> None:
        self.database = database
        self.accounts = accounts
        self.tables: dict[str, Table] = {}
        self.down = False
        self.sent: list[str] = []
        self.while_querying: Callable[[], None] = lambda: None

    async def connect(self, **kw: Any) -> _Connection:
        if self.down:
            raise ConnectionRefusedError("connection refused")
        password, _ = self.accounts.get(kw["user"], (None, False))
        if password is None or password != kw["password"]:
            raise asyncpg.InvalidPasswordError(f"账号 {kw['user']} 登录不了")
        if kw["database"] != self.database:
            raise asyncpg.InvalidCatalogNameError(f'database "{kw["database"]}" does not exist')
        return _Connection(self, kw["user"])

    async def create_pool(self, **kw: Any) -> _Pool:
        return _Pool(self, kw)


class _Pool:
    def __init__(self, dw: FakeWarehouse, kw: dict[str, Any]) -> None:
        self._dw, self._kw = dw, kw

    async def acquire(self) -> _Connection:
        return await self._dw.connect(**self._kw)

    async def release(self, _conn: _Connection) -> None: ...

    async def close(self) -> None: ...

    def terminate(self) -> None: ...


class _Connection:
    def __init__(self, dw: FakeWarehouse, account: str) -> None:
        self._dw, self._account = dw, account
        self._read_only = False
        self._path = ""

    @asynccontextmanager
    async def transaction(self, *, readonly: bool) -> AsyncIterator[None]:
        self._read_only = readonly
        yield
        self._read_only, self._path = False, ""

    async def execute(self, sql: str) -> None:
        if sql.startswith("SET LOCAL search_path = "):
            self._path = sql.removeprefix("SET LOCAL search_path = ")
        else:
            assert sql.startswith("SET LOCAL statement_timeout"), sql

    async def close(self, timeout: float) -> None: ...

    async def prepare(self, sql: str) -> _Prepared:
        return _Prepared(self, sql)

    def answer(self, sql: str, params: tuple[Any, ...]) -> tuple[list[Column], list[Any]]:
        tables = self._dw.tables
        if "server_version" in sql:
            return [("current_setting", "text")], [("17.2",)]
        if "has_database_privilege" in sql:
            return [("can_write", "bool")], [(self._dw.accounts[self._account][1],)]
        if "FROM pg_attribute" in sql:
            table = tables.get(params[1])
            names = [("name", "name"), ("type", "text"), ("comment", "text")]
            return names, list(table.columns) if table else []
        if "FROM pg_class" in sql:
            rows = [(name, t.comment, len(t.rows)) for name, t in sorted(tables.items())]
            return [("relname", "name"), ("comment", "text"), ("rows", "int8")], rows
        assert self._read_only, "取数要放在只读事务里"
        assert self._path == f'"{SCHEMA}", public', "要按数据源里填的 Schema 找表"
        self._dw.while_querying()
        self._dw.sent.append(sql)
        return _Database(tables).ask(sql, params)


type Column = tuple[str, str]


class _Prepared:
    def __init__(self, conn: _Connection, sql: str) -> None:
        self._conn, self._sql = conn, sql
        self._columns: list[Column] = []

    async def fetch(self, *params: Any) -> list[tuple[Any, ...]]:
        self._columns, rows = self._conn.answer(self._sql, params)
        return rows

    def get_attributes(self) -> list[Any]:
        return [SimpleNamespace(name=n, type=SimpleNamespace(name=t)) for n, t in self._columns]


_FORMATS: dict[str, Callable[[date], str]] = {
    "YYYY-MM-DD": lambda d: d.isoformat(),
    "YYYY-MM": lambda d: f"{d:%Y-%m}",
    'YYYY-"Q"Q': lambda d: f"{d.year}-Q{(d.month + 2) // 3}",
    "YYYY": lambda d: f"{d.year}",
}
_PLAIN = (
    (re.compile(r"CAST\((\$\d+) AS DATE\)"), r"\1"),
    (re.compile(r"= ANY\((\$\d+)\)"), r"IN (SELECT value FROM json_each(\1))"),
    (re.compile(r"\$(\d+)"), r"?\1"),
)


def _to_char(value: Any, pattern: str) -> str | None:
    return None if value is None else _FORMATS[pattern](date.fromisoformat(str(value)[:10]))


def _date_trunc(unit: str, value: Any) -> str | None:
    assert unit == "week", unit
    if value is None:
        return None
    day = date.fromisoformat(value)
    return (day - timedelta(days=day.weekday())).isoformat()


class _Database:
    def __init__(self, tables: dict[str, Table]) -> None:
        self._types = {n: t.split("(")[0] for table in tables.values() for n, t, _ in table.columns}
        self._db = sqlite3.connect(":memory:")
        self._db.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DML, False)
        self._db.execute(f"ATTACH ':memory:' AS {SCHEMA}")
        self._db.create_function("to_char", 2, _to_char)
        self._db.create_function("date_trunc", 2, _date_trunc)
        for name, table in tables.items():
            columns = [c[0] for c in table.columns]
            self._db.execute(f"CREATE TABLE {SCHEMA}.{name} ({', '.join(columns)})")
            self._db.executemany(
                f"INSERT INTO {SCHEMA}.{name} VALUES ({', '.join('?' * len(columns))})",
                [[_stored(row[c]) for c in columns] for row in table.rows],
            )

    def ask(self, sql: str, params: Sequence[Any]) -> tuple[list[Column], list[Any]]:
        for wrong, right in _PLAIN:
            sql = wrong.sub(right, sql)
        try:
            cursor = self._db.execute(sql, [_stored(p) for p in params])
            rows = cursor.fetchall()
        except sqlite3.Error as exc:
            raise _refused(str(exc)) from exc
        names = [re.sub(r":\d+$", "", d[0]) for d in cursor.description]
        columns = [
            (n, self._types.get(n) or _type([r[i] for r in rows])) for i, n in enumerate(names)
        ]
        return columns, [
            tuple(_shown(v, t) for v, (_, t) in zip(r, columns, strict=True)) for r in rows
        ]


def _refused(message: str) -> Exception:
    if missing := re.match(r"no such column: (\S+)", message):
        return asyncpg.UndefinedColumnError(f'column "{missing[1]}" does not exist')
    if missing := re.match(r"no such table: (\S+)", message):
        return asyncpg.UndefinedTableError(f'relation "{missing[1]}" does not exist')
    return asyncpg.PostgresSyntaxError(message)


def _stored(value: Any) -> Any:
    if isinstance(value, list):
        return json.dumps([_stored(v) for v in value], ensure_ascii=False)
    if isinstance(value, Decimal):
        return float(value)
    return value.isoformat() if isinstance(value, date) else value


def _type(values: Sequence[Any]) -> str:
    some = next((v for v in values if v is not None), None)
    if isinstance(some, int):
        return "int8"
    return "float8" if isinstance(some, float) else "text"


def _shown(value: Any, kind: str) -> Any:
    if value is None:
        return None
    if kind == "date":
        return date.fromisoformat(value)
    return Decimal(str(value)) if kind == "numeric" else value
