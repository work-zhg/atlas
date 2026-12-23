"""分析库的替身：代替 asyncpg，表放在内存里。

★ 平台发给分析库的只有两种语句：读表结构的几条（认语句里的特征），和 SqlCompiler 生成的 SELECT
  （用 sqlglot 解析成语法树，按下面这几种写法算）。没见过的写法抛 NotImplementedError。
★ 账号、密码、库名、字段不对时抛的是 asyncpg 真的那几种异常，方言的翻译照常走。
"""

from __future__ import annotations

import operator
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date
from types import SimpleNamespace
from typing import Any

import asyncpg
import sqlglot
from sqlglot import exp

__all__ = ["FakeWarehouse", "Table"]

type Row = dict[str, Any]


@dataclass
class Table:
    comment: str
    #: (列名, 类型, 说明)
    columns: list[tuple[str, str, str]]
    rows: list[Row] = field(default_factory=list)

    def drop_column(self, name: str) -> None:
        self.columns = [c for c in self.columns if c[0] != name]
        for row in self.rows:
            del row[name]

    def add_column(self, name: str, kind: str, comment: str) -> None:
        self.columns.append((name, kind, comment))
        for row in self.rows:
            row[name] = None

    def rename_column(self, old: str, new: str) -> None:
        self.columns = [(new if n == old else n, t, c) for n, t, c in self.columns]
        for row in self.rows:
            row[new] = row.pop(old)


class FakeWarehouse:
    def __init__(self, database: str, accounts: dict[str, tuple[str, bool]]) -> None:
        self.database = database
        #: 账号 → (密码, 能不能写)
        self.accounts = accounts
        self.tables: dict[str, Table] = {}

    async def connect(self, **kw: Any) -> _Connection:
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

    @asynccontextmanager
    async def transaction(self, *, readonly: bool) -> AsyncIterator[None]:
        self._read_only = readonly
        yield
        self._read_only = False

    async def execute(self, sql: str) -> None:
        assert sql.startswith("SET LOCAL statement_timeout"), sql

    async def close(self, timeout: float) -> None: ...

    async def prepare(self, sql: str) -> _Prepared:
        return _Prepared(self, sql)

    def answer(self, sql: str, params: tuple[Any, ...]) -> tuple[list[str], list[tuple[Any, ...]]]:
        tables = self._dw.tables
        if "server_version" in sql:
            return ["current_setting"], [("17.2",)]
        if "has_database_privilege" in sql:
            return ["can_write"], [(self._dw.accounts[self._account][1],)]
        if "FROM pg_attribute" in sql:
            table = tables.get(params[1])
            return ["name", "type", "comment"], list(table.columns) if table else []
        if "FROM pg_class" in sql:
            rows = [(name, t.comment, len(t.rows)) for name, t in sorted(tables.items())]
            return ["relname", "comment", "rows"], rows
        assert self._read_only, "取数要放在只读事务里"
        return _Query(tables, sql, params).run()


class _Prepared:
    def __init__(self, conn: _Connection, sql: str) -> None:
        self._conn, self._sql = conn, sql
        self._names: list[str] = []

    async def fetch(self, *params: Any) -> list[tuple[Any, ...]]:
        self._names, rows = self._conn.answer(self._sql, params)
        return rows

    def get_attributes(self) -> list[Any]:
        return [SimpleNamespace(name=n) for n in self._names]


_FORMATS: dict[str, Callable[[date], str]] = {
    "YYYY-MM-DD": lambda d: d.isoformat()[:10],
    "YYYY-MM": lambda d: f"{d:%Y-%m}",
    'YYYY-"Q"Q': lambda d: f"{d.year}-Q{(d.month + 2) // 3}",
    "YYYY": lambda d: f"{d.year}",
}
_BINARY: dict[type[exp.Expression], Callable[[Any, Any], Any]] = {
    exp.Add: operator.add,
    exp.Sub: operator.sub,
    exp.Mul: operator.mul,
    exp.Div: operator.truediv,
    exp.EQ: operator.eq,
    exp.GTE: operator.ge,
    exp.LT: operator.lt,
}
_AGGREGATES: dict[type[exp.Expression], Callable[[list[Any]], Any]] = {
    exp.Sum: sum,
    exp.Min: min,
    exp.Max: max,
    exp.Avg: lambda values: sum(values) / len(values),
}


class _Query:
    """SqlCompiler 生成的一条 SELECT。"""

    def __init__(self, tables: dict[str, Table], sql: str, params: tuple[Any, ...]) -> None:
        self.params = params
        self.tree = sqlglot.parse_one(sql, read="postgres")
        source = self.tree.find(exp.Table)
        assert source is not None and source.db == "publish", sql
        if source.name not in tables:
            raise asyncpg.UndefinedTableError(f'relation "publish.{source.name}" does not exist')
        self.table = tables[source.name]

    def run(self) -> tuple[list[str], list[tuple[Any, ...]]]:
        items = self.tree.expressions
        names = [i.alias_or_name for i in items]
        where = self.tree.args.get("where")
        rows = [r for r in self.table.rows if where is None or self.value(where.this, r) is True]
        group = self.tree.args.get("group")
        by = [items[int(g.this) - 1].unalias() for g in group.expressions] if group else []
        if by or any(i.find(exp.AggFunc) for i in items):
            parts: dict[Any, list[Row]] = {} if by else {(): rows}
            for r in rows if by else []:
                parts.setdefault(tuple(self.value(b, r) for b in by), []).append(r)
            out = [
                tuple(self.value(i, p[0] if p else {}, p) for i in items) for p in parts.values()
            ]
        else:
            out = [tuple(self.value(i, r) for i in items) for r in rows]
        order = self.tree.args.get("order")
        for item in reversed(order.expressions if order else []):
            at = self._position(item.this, names)
            # 空值升序时在最后、降序时在最前，和 PostgreSQL 一样
            out.sort(key=lambda r, at=at: (r[at] is None, r[at]), reverse=bool(item.args["desc"]))
        limit = self.tree.args.get("limit")
        return names, out[: int(limit.expression.this)] if limit else out

    @staticmethod
    def _position(e: exp.Expression, names: list[str]) -> int:
        return int(e.this) - 1 if isinstance(e, exp.Literal) else names.index(e.name)

    def value(self, e: Any, row: Row, group: list[Row] | None = None) -> Any:
        def sub(x: Any) -> Any:
            return self.value(x, row, group)

        kind = type(e)
        if kind in (exp.Alias, exp.Paren):
            return sub(e.this)
        if kind is exp.Column:
            if e.name not in {c[0] for c in self.table.columns}:
                raise asyncpg.UndefinedColumnError(f'column "{e.name}" does not exist')
            return row.get(e.name)
        if kind is exp.Literal:
            return e.this if e.is_string else float(e.this) if "." in e.this else int(e.this)
        if kind is exp.Parameter:
            return self.params[int(e.this.this) - 1]
        if kind is exp.Neg:
            v = sub(e.this)
            return None if v is None else -v
        if kind is exp.Cast:
            v = sub(e.this)
            return float(v) if e.to.this is exp.DataType.Type.DOUBLE and v is not None else v
        if kind is exp.Nullif:
            v = sub(e.this)
            return None if v == sub(e.expression) else v
        if kind in (exp.ToChar, exp.TimeToStr):
            v = sub(e.this)
            pattern = e.args["format"].this
            return None if v is None else _FORMATS[_pg_format(pattern)](v)
        if kind is exp.And:
            return sub(e.this) is True and sub(e.expression) is True
        if kind is exp.Not:
            v = sub(e.this)
            return None if v is None else not v
        if kind is exp.EQ and isinstance(e.expression, exp.Any):
            v = sub(e.this)
            return None if v is None else v in sub(e.expression.this)
        if kind is exp.Count:
            assert group is not None
            if isinstance(e.this, exp.Distinct):
                arg = e.this.expressions[0]
                return len({v for r in group if (v := self.value(arg, r)) is not None})
            if isinstance(e.this, exp.Star):
                return len(group)
            return sum(self.value(e.this, r) is not None for r in group)
        if kind in _AGGREGATES:
            assert group is not None
            values = [v for r in group if (v := self.value(e.this, r)) is not None]
            return _AGGREGATES[kind](values) if values else None
        if kind in _BINARY:
            left, right = sub(e.this), sub(e.expression)
            if left is None or right is None:
                return None
            if isinstance(left, float) or isinstance(right, float):
                left, right = _as_float(left), _as_float(right)
            return _BINARY[kind](left, right)
        raise NotImplementedError(f"{kind.__name__}：{e.sql()}")


def _as_float(value: Any) -> Any:
    return value if isinstance(value, date) else float(value)


def _pg_format(pattern: str) -> str:
    """sqlglot 会把格式串换成 strftime 的写法，换回来。"""
    return pattern.replace("%Y", "YYYY").replace("%m", "MM").replace("%d", "DD")
