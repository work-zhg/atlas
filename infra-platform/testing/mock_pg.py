"""假的 PostgreSQL 驱动：单元测试不连数据库，表放在内存的字典里。

被测代码一行不改：SQLAlchemy 照常建会话、过滤租户、编译语句、管事务，到了「把语句发给驱动」这一步
才落到这里 —— 不解析 SQL 文本，直接按 SQLAlchemy 的语句结构算出结果。

★ 全仓的单元测试都用它：unit_env（pytest 插件）装上，每个用例前 reset。
★ 地址里库名不同就是不同的库，各存各的。
★ 只实现用到的写法；遇到没见过的抛 NotImplementedError，不猜。
★ 照数据库的规矩管：非空、唯一、外键（含级联删除、置空），不合规抛 IntegrityError；回滚、
  保存点都真的退回去。
★ 管不到的：并发时的锁、执行计划、真实库里的排序规则、数据库视图、迁移脚本里的 SQL
  （迁移里的 Python 逻辑用 mock_alembic 测）。
"""

from __future__ import annotations

import copy
import json
import operator
import re
import threading
from collections.abc import Callable, Iterable, Iterator
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import Enum
from functools import cache
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from greenlet import getcurrent
from sql_text import compile_text
from sqlalchemy.dialects import registry
from sqlalchemy.dialects.postgresql.asyncpg import PGDialect_asyncpg, PGExecutionContext_asyncpg
from sqlalchemy.dialects.postgresql.dml import OnConflictDoUpdate
from sqlalchemy.sql import elements, functions, operators, selectable
from sqlalchemy.sql.dml import Delete, Insert, Update
from sqlalchemy.sql.operators import json_getitem_op, json_path_getitem_op
from sqlalchemy.util import await_only

__all__ = ["URL", "down", "install", "keep_as_seed", "on_sql", "reset", "rows", "table"]

#: 测试里要写数据库地址时用它；主机名不存在，真去连会失败
URL = "postgresql+asyncpg://unit-test.invalid/atlas_test"

type Row = dict[str, Any]
#: 一行里每个 FROM 元素（按名字）各自的值；外连接没对上的是 None。
#: 用名字不用对象：加租户条件时语句会被复制，同一张表的别名就成了不同的对象
type Env = dict[str, Row | None]


# ───────────────────────────── 驱动的门面（DBAPI）


class Error(Exception):
    pass


class IntegrityError(Error):
    pass


class DataError(Error):
    pass


class UniqueViolation(IntegrityError):
    def __init__(self, name: str, key: list[Any]) -> None:
        super().__init__(f"违反唯一约束 {name}：{key}")


class _Driver:
    """SQLAlchemy 当成 DBAPI 模块用的东西。"""

    paramstyle = "numeric_dollar"
    Error = Error
    IntegrityError = IntegrityError
    DataError = DataError
    Binary = bytes
    for _name in (
        "InterfaceError",
        "DatabaseError",
        "OperationalError",
        "ProgrammingError",
        "InternalError",
        "NotSupportedError",
        "InvalidCachedStatementError",
        "InternalServerError",
        "Warning",
    ):
        locals()[_name] = type(_name, (Error,), {})


class _Connection:
    def __init__(self, database: str) -> None:
        self.database = database
        #: 自动提交：每条语句做完就算数
        self.autocommit = False
        #: 撤销用：按发生的次序记下怎么退回去
        self.undo: list[Callable[[], None]] = []
        self.savepoints: dict[str, int] = {}

    def cursor(self, *_: Any, **__: Any) -> _Cursor:
        return _Cursor(self)

    def set_isolation_level(self, level: str) -> None:
        self.autocommit = level == "autocommit"

    def commit(self) -> None:
        self.undo.clear()

    def rollback(self) -> None:
        self.rollback_to(0)

    def rollback_to(self, mark: int) -> None:
        while len(self.undo) > mark:
            self.undo.pop()()

    def close(self) -> None:
        self.rollback()
        with _LOCK_FREED:  # 连接一断，它占的会话级锁就放开
            for name in [n for n, owner in _LOCKS.items() if owner is self]:
                del _LOCKS[name]
            _LOCK_FREED.notify_all()

    def lock(self, name: str, *, wait: bool) -> bool:
        """会话级的锁（pg_advisory_lock）：真的互斥，等到别的连接放开。"""
        with _LOCK_FREED:
            free = lambda: _LOCKS.get(name) in (None, self)  # noqa: E731
            if not free() and not (wait and _LOCK_FREED.wait_for(free, timeout=30)):
                if wait:
                    raise TimeoutError(f"等锁 {name} 超过 30 秒")
                return False
            _LOCKS[name] = self
            return True

    terminate = close


class _Cursor:
    arraysize = 1

    def __init__(self, conn: _Connection) -> None:
        self.conn = conn
        self.description: list[tuple[Any, ...]] | None = None
        self.rowcount = -1
        self.rows: list[tuple[Any, ...]] = []

    def run(self, context: Any) -> None:
        compiled = context.compiled
        if compiled is None:
            raise NotImplementedError(f"直接写的 SQL：{context.statement}")
        self.rowcount = 0
        _CURRENT.set(_database(self.conn.database))
        if isinstance(compiled.statement, sa.schema.ExecutableDDLElement):
            if isinstance(compiled.statement, sa.schema.CreateTable):
                _store().of(compiled.statement.element)
            return  # 建索引、改列：用到时照模型来
        many = context.execute_style.name == "INSERTMANYVALUES"
        # IN 的列表在 compiled_parameters 里已经拆成了一个个，要用没拆的：拿执行时给的参数重算
        for given, params in zip(context.given, context.compiled_parameters, strict=True):
            whole = compiled.construct_params(
                given,
                extracted_parameters=context.extracted_parameters,
                escape_names=False,
                _check=False,
            )
            _Statement(self, compiled, whole | params, many=many).run()
        if self.conn.autocommit:
            self.conn.commit()

    def fetchall(self) -> list[tuple[Any, ...]]:
        rows, self.rows = self.rows, []
        return rows

    def fetchone(self) -> tuple[Any, ...] | None:
        return self.rows.pop(0) if self.rows else None

    def fetchmany(self, size: int | None = None) -> list[tuple[Any, ...]]:
        n = size or self.arraysize
        out, self.rows = self.rows[:n], self.rows[n:]
        return out

    def close(self) -> None:
        self.rows = []

    async def _async_soft_close(self) -> None:
        """结果已经取回来了，只是游标不再用：行要留着。"""


async def _instant() -> None: ...


class _Context(PGExecutionContext_asyncpg):
    #: 执行时给的参数（一组一项）
    given: list[dict[str, Any]]
    extracted_parameters: Any = None

    @classmethod
    def _init_compiled(cls, *args: Any, **kw: Any) -> Any:  # type: ignore[override]
        # 位置参数的第 6 个是 parameters，见 DefaultExecutionContext._init_compiled
        cls.given = list(args[5]) or [{}]
        self = super()._init_compiled(*args, **kw)
        self.given = cls.given
        return self


class MockDialect(PGDialect_asyncpg):
    execution_ctx_cls = _Context
    driver = "asyncpg"
    supports_statement_cache = True
    # 一次插多行是一条语句，不分批
    insertmanyvalues_page_size = 10**9
    insertmanyvalues_max_parameters = 10**9
    server_version_info = (17, 0)
    default_schema_name = "public"
    default_isolation_level = "READ COMMITTED"

    @classmethod
    def import_dbapi(cls) -> Any:
        return _Driver

    def initialize(self, connection: Any) -> None:
        pass

    def has_table(self, connection: Any, table_name: str, *_: Any, **__: Any) -> bool:
        return table_name in _database(connection.engine.url.database or "").tables

    def on_connect(self) -> None:
        return None

    def connect(self, *_: Any, **options: Any) -> Any:
        if options.get("database") in _DOWN:
            raise ConnectionRefusedError(f"连不上库 {options['database']}（mock_pg.down）")
        return _Connection(options.get("database") or "")

    def is_disconnect(self, *_: Any) -> bool:
        return False

    def do_ping(self, dbapi_connection: Any) -> bool:
        return True

    def do_execute(self, cursor: Any, statement: str, parameters: Any, context: Any = None) -> None:
        if getattr(getcurrent(), "__sqlalchemy_greenlet_provider__", False):
            await_only(_instant())  # 异步连接要求中间等过一次；马上返回，不让出事件循环
        cursor.run(context)

    def do_executemany(
        self, cursor: Any, statement: str, parameters: Any, context: Any = None
    ) -> None:
        cursor.run(context)


def install() -> None:
    """从现在起，postgresql+asyncpg://… 的引擎都用这个驱动，不连数据库。"""
    registry.register("postgresql.asyncpg", __name__, "MockDialect")


# ───────────────────────────── 表里的数据


class _Store:
    def __init__(self) -> None:
        self.rows: dict[str, list[Row]] = {}
        self.ids: dict[str, int] = {}
        self.tables: dict[str, sa.Table] = {}

    def copy(self) -> _Store:
        out = _Store()
        out.rows = {name: deepcopy(rows) for name, rows in self.rows.items()}
        out.ids, out.tables = dict(self.ids), dict(self.tables)
        return out

    def of(self, table: sa.Table) -> list[Row]:
        self.tables[table.name] = table
        return self.rows.setdefault(table.name, [])

    def next_id(self, table: sa.Table) -> int:
        n = self.ids[table.name] = self.ids.get(table.name, 0) + 1
        return n


#: 库名 → 这个库里的表。地址不同的库各存各的
_STORES: dict[str, _Store] = {}
#: 正在执行的语句是在哪个库上
_CURRENT: ContextVar[_Store] = ContextVar("mock_pg_store")
#: 连不上的库
_DOWN: set[str] = set()
#: 会话级的锁：锁名 → 占着它的连接
_LOCKS: dict[str, _Connection] = {}
_LOCK_FREED = threading.Condition()

#: 结果列的类型编号：只有数值类型的列会看它，一律当 numeric
_NUMERIC = 1700

#: 直接写的 SQL 由用例给出的回答
_ANSWERS: dict[str, Callable[[dict[str, Any]], tuple[list[str], list[Any]]]] = {}
#: 每个用例开始时表里就有的行（相当于迁移写进去的种子数据）
_SEEDS: dict[str, _Store] = {}


def _store() -> _Store:
    return _CURRENT.get()


def _database(name: str) -> _Store:
    return _STORES.setdefault(name, _Store())


def reset() -> None:
    """全部库回到种子数据的样子；没有种子就是空表。"""
    _STORES.clear()
    _ANSWERS.clear()
    _DOWN.clear()
    for name, seed in _SEEDS.items():
        _STORES[name] = seed.copy()


def keep_as_seed() -> None:
    """把现在表里的内容定为种子：之后每次 reset 都回到这里。"""
    _SEEDS.clear()
    _SEEDS.update({name: store.copy() for name, store in _STORES.items()})


def on_sql(part: str, answer: Callable[[dict[str, Any]], tuple[list[str], list[Any]]]) -> None:
    """直接写的 SQL（text()）里有 part 这段字时怎么回答：answer(参数) → (列名, 各行)。

    reset 后失效。
    """
    _ANSWERS[part] = answer


def down(database: str) -> None:
    """这个库从现在起连不上（测数据库故障时用）。reset 后恢复。"""
    _DOWN.add(database)


def table(model: Any, database: str = "atlas_test") -> list[Row]:
    """一张表里的行本身（不是拷贝）：on_sql 的回答要改数据时用。"""
    if isinstance(model, str):
        return _database(database).rows[model]
    return _database(database).of(getattr(model, "__table__", model))


def rows(table: Any, database: str | None = None) -> list[Row]:
    """直接看一张表里存了什么（断言用）。表可以给模型、Table 或表名；只有一个库时不用给库名。"""
    name = table if isinstance(table, str) else getattr(table, "__table__", table).name
    stores = [_STORES[database]] if database else list(_STORES.values())
    return [dict(r) for s in stores for r in s.rows.get(name, [])]


def _hashable(value: Any) -> Any:
    """去重用的键：jsonb、数组的值是字典、列表，不能直接放进集合。"""
    if isinstance(value, dict):
        return frozenset((k, _hashable(v)) for k, v in value.items())
    if isinstance(value, list | tuple):
        return tuple(_hashable(v) for v in value)
    return value


def _plain(value: Any) -> Any:
    """存进库里的样子：枚举变成它的值，列表是一份拷贝。"""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict | list):
        return copy.deepcopy(value)
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.astimezone(UTC)
    return value


# ───────────────────────────── 约束


def _expr(e: Any) -> Callable[[Row], Any]:
    if isinstance(e, sa.Column):
        return lambda r: r[e.name]
    if isinstance(e, elements.TextClause):
        return compile_text(e.text)
    return lambda r: _Eval({}, {}).value(e, {t.name: r for t in _tables_of(e)})


def _tables_of(e: Any) -> set[Any]:
    return {c.table for c in sa.sql.visitors.iterate(e) if isinstance(c, sa.Column)}


def _names(items: Any) -> frozenset[str]:
    return frozenset(getattr(i, "name", None) or str(i) for i in items)


@dataclass
class _Unique:
    name: str
    columns: frozenset[str]
    #: 哪几样合起来唯一
    parts: list[Callable[[Row], Any]]
    #: 只管哪些行；None = 全部
    only: Callable[[Row], Any] | None = None

    def other(self, table: sa.Table, row: Row) -> Row | None:
        """库里和这一行撞了的那一行。"""
        only = self.only or (lambda _r: True)
        key = [p(row) for p in self.parts]
        if None in key or not only(row):
            return None
        for r in _store().of(table):
            if r is not row and only(r) and [p(r) for p in self.parts] == key:
                return r
        return None


@cache
def _uniques(table: sa.Table) -> list[_Unique]:
    return list(_find_uniques(table))


def _find_uniques(table: sa.Table) -> Iterator[_Unique]:
    for c in table.constraints:
        if isinstance(c, sa.UniqueConstraint | sa.PrimaryKeyConstraint):
            yield _Unique(str(c.name), _names(c.columns), [_expr(col) for col in c.columns])
    for i in table.indexes:
        if i.unique:
            where = i.dialect_options["postgresql"]["where"]
            yield _Unique(
                str(i.name),
                _names(i.expressions),
                [_expr(e) for e in i.expressions],
                _expr(where) if where is not None else None,
            )


@cache
def _checks(table: sa.Table) -> list[tuple[str, Callable[[Row], Any]]]:
    return [
        (str(c.name), _expr(c.sqltext))
        for c in table.constraints
        if isinstance(c, sa.CheckConstraint)
    ]


def _number(kind: sa.Numeric[Any], value: Any) -> Any:
    if isinstance(kind, sa.Float):
        return float(value)
    out = Decimal(str(value))
    return out if kind.scale is None else out.quantize(Decimal(1).scaleb(-kind.scale))


def _check_row(table: sa.Table, row: Row) -> None:
    _check_values(table, row)
    _check_keys(table, row)


def _check_values(table: sa.Table, row: Row) -> None:
    for c in table.columns:
        # asyncpg 收到字符串写法的 uuid 会自己转
        if isinstance(c.type, sa.Uuid) and isinstance(row[c.name], str):
            row[c.name] = UUID(row[c.name])
        value = row[c.name]
        if not c.nullable and value is None:
            raise IntegrityError(f"{table.name}.{c.name} 不能为空")
        if isinstance(c.type, sa.Numeric) and value is not None:
            row[c.name] = _number(c.type, value)
        if isinstance(value, str) and "\x00" in value:
            raise DataError(f"{table.name}.{c.name} 里有 NUL，PostgreSQL 收不下")
        limit = getattr(c.type, "length", None)
        if limit and isinstance(value, str) and len(value) > limit:
            raise DataError(f"{table.name}.{c.name} 最长 {limit}，给了 {len(value)}")
    for name, check in _checks(table):
        if check(row) is False:
            raise IntegrityError(f"违反检查约束 {name}：{row}")


def _check_keys(table: sa.Table, row: Row) -> None:
    for u in _uniques(table):
        if u.other(table, row) is not None:
            raise UniqueViolation(u.name, [p(row) for p in u.parts])
    for fk in table.foreign_key_constraints:
        local = [row[c.name] for c in fk.columns]
        remote = [e.column.name for e in fk.elements]
        if None not in local and not any(
            [r[n] for n in remote] == local for r in _store().of(fk.referred_table)
        ):
            raise IntegrityError(f"违反外键 {fk.name}：{fk.referred_table.name} 里没有 {local}")


def _referring(table: sa.Table) -> Iterator[tuple[sa.Table, sa.ForeignKeyConstraint]]:
    for t in table.metadata.tables.values():
        for fk in t.foreign_key_constraints:
            if fk.referred_table is table:
                yield t, fk


# ───────────────────────────── 一条语句


class _Statement:
    def __init__(
        self, cursor: _Cursor, compiled: Any, params: dict[str, Any], *, many: bool = False
    ) -> None:
        self.cursor = cursor
        self.many = many
        self.conn = cursor.conn
        self.compiled = compiled
        self.params = params
        binds = {b.key: params[name] for b, name in compiled.bind_names.items() if name in params}
        self.eval = _Eval(binds, params)

    def run(self) -> None:
        # ORM 的语句：加上了租户条件、展开了实体的那一份在编译结果里
        stmt = self.compiled.statement
        state = self.compiled.compile_state
        if isinstance(stmt, Insert | Update | Delete) and self.compiled.effective_returning:
            self._returns(
                [(c.name,) for c in [*self.compiled.effective_returning, *self._sentinels()]], []
            )
        if isinstance(stmt, sa.Select | sa.CompoundSelect):
            final = getattr(state, "statement", None)
            self._select(final if final is not None else stmt)
        elif isinstance(stmt, Insert):
            self._insert(stmt)
        elif isinstance(stmt, Update):
            self._update(stmt, getattr(state, "statement", None))
        elif isinstance(stmt, Delete):
            self._delete(stmt, getattr(state, "statement", None))
        elif isinstance(stmt, elements._IdentifiedClause):
            self._savepoint(stmt)
        elif isinstance(stmt, elements.TextClause):
            self._text(stmt.text)
        else:
            raise NotImplementedError(f"语句：{stmt}")

    def _text(self, sql: str) -> None:
        """直接写的 SQL 不解析：只认用例登记过的（on_sql）和锁。"""
        for part, answer in _ANSWERS.items():
            if part in sql:
                names, rows = answer(self.params)
                self._returns([(n,) for n in names], rows)
                return
        if sql.strip().lower() == "select 1":
            self._returns([("?column?",)], [(1,)])
        elif m := re.search(r"pg_(try_)?advisory_lock\((.*)\)", sql):
            got = self.conn.lock(m[2], wait=not m[1])
            self._returns([("locked",)], [(got if m[1] else None,)])
        elif "pg_try_advisory" in sql:
            self._returns([("locked",)], [(True,)])  # 用例一个接一个跑，不用真的锁
        elif "pg_advisory" in sql:
            self._returns([("lock",)], [(None,)])
        else:
            raise NotImplementedError(f"直接写的 SQL，用例要用 mock_pg.on_sql 给出回答：{sql}")

    def _returns(self, names: list[tuple[str, ...]], rows: list[tuple[Any, ...]]) -> None:
        self.cursor.description = [(*n, _NUMERIC, None, None, None, None, None) for n in names]
        self.cursor.rows += rows
        self.cursor.rowcount += len(rows)

    def _select(self, stmt: Any) -> None:
        rows = self.eval.select(stmt, {})
        self._returns([(c.name,) for c in self.compiled._result_columns], rows)

    def _sentinels(self) -> list[Any]:
        """一次插多行时 SQLAlchemy 在结果末尾多要的列：拿来把结果和参数对上。"""
        many = self.compiled._insertmanyvalues if self.many else None
        return [*(many.sentinel_columns or ())] if many is not None else []

    def _returning(self, stmt: Any, row: Row) -> None:
        cols = [*(self.compiled.effective_returning or ()), *self._sentinels()]
        if cols:
            values = tuple(self.eval.value(c, {stmt.table.name: row}) for c in cols)
            self._returns([(c.name,) for c in cols], [values])
            self.cursor.rowcount -= 1

    def _savepoint(self, stmt: Any) -> None:
        if isinstance(stmt, elements.RollbackToSavepointClause):
            self.conn.rollback_to(self.conn.savepoints[stmt.ident])
        elif not isinstance(stmt, elements.ReleaseSavepointClause):
            self.conn.savepoints[stmt.ident] = len(self.conn.undo)

    # ── 写

    def _insert(self, stmt: Insert) -> None:
        if not stmt._multi_values:
            self._insert_row(stmt, self.params)
            return
        # 一条语句插多行：第 i 行的参数叫「列名_m序号」
        count = sum(len(rows) for rows in stmt._multi_values)
        for i in range(count):
            end = f"_m{i}"
            row = {k.removesuffix(end): v for k, v in self.params.items() if k.endswith(end)}
            # 第一行里取自列默认值的参数不带序号
            self._insert_row(stmt, self.params | row if i == 0 else row, i)

    def _insert_row(self, stmt: Insert, params: dict[str, Any], nth: int = 0) -> None:
        table: Any = stmt.table
        row: Row = {}
        given = self._given(stmt, nth)
        for c in table.columns:
            expr = given.get(c, given.get(c.key))
            if isinstance(expr, sa.ClauseElement) and not isinstance(expr, elements.BindParameter):
                row[c.name] = self._stored(c, self.eval.value(expr, {}))
            elif c.key in params:
                row[c.name] = self._stored(c, params[c.key])
            elif c.identity is not None or c is table.autoincrement_column:
                row[c.name] = _store().next_id(table)
            else:
                row[c.name] = self._server_default(c)
        _check_values(table, row)
        clause = stmt._post_values_clause
        if clause is not None and (other := self._conflict(table, row, clause)) is not None:
            if isinstance(clause, OnConflictDoUpdate):
                self._upsert(stmt, clause, other, row)
            return
        _check_keys(table, row)
        rows = _store().of(table)
        rows.append(row)
        self.conn.undo.append(lambda: _drop(rows, row))
        self.cursor.rowcount += 1
        self._returning(stmt, row)

    def _stored(self, column: Any, value: Any) -> Any:
        """这一列存进去的样子。JSON 走引擎配的序列化：序列化不了的、带 NUL 的，和真库一样报错。"""
        dialect = self.compiled.dialect
        if value is None or not isinstance(column.type.dialect_impl(dialect), sa.JSON):
            return _plain(value)
        text = (dialect._json_serializer or json.dumps)(value)
        if "\\u0000" in text:
            raise DataError(f"{column} 的 JSON 里有 \\u0000，jsonb 收不下")
        return json.loads(text)

    @staticmethod
    def _conflict(table: Any, row: Row, clause: Any) -> Row | None:
        """ON CONFLICT 认的那个唯一约束上，和这一行撞了的。撞在别的约束上照样报错。"""
        uniques = _uniques(table)
        if clause.constraint_target is not None:
            uniques = [u for u in uniques if u.name == clause.constraint_target]
        elif clause.inferred_target_elements is not None:
            wanted = _names(
                e if not isinstance(e, str) else sa.column(e)
                for e in clause.inferred_target_elements
            )
            partial = clause.inferred_target_whereclause is not None
            uniques = [u for u in uniques if u.columns == wanted and (partial or u.only is None)]
        if not uniques:
            raise Error(f"{table.name} 没有和 ON CONFLICT 对得上的唯一约束")
        return next((o for u in uniques if (o := u.other(table, row)) is not None), None)

    @staticmethod
    def _given(stmt: Insert, nth: int) -> dict[Any, Any]:
        """values(…) 里写的，第 nth 行。"""
        if not stmt._multi_values:
            return dict(stmt._values or {})
        row = [r for rows in stmt._multi_values for r in rows][nth]
        if isinstance(row, dict):
            return row
        return dict(zip(stmt.table.columns, row, strict=False))  # type: ignore[arg-type]

    def _upsert(self, stmt: Insert, clause: OnConflictDoUpdate, row: Row, new: Row) -> None:
        """ON CONFLICT DO UPDATE：改已经在库里的那一行。"""
        table: Any = stmt.table
        env = {table.name: row, "excluded": new}
        if (only := clause.update_whereclause) is not None and self.eval.value(
            only, env
        ) is not True:
            return
        values = {}
        for key, v in clause.update_values_to_set:
            is_sql = isinstance(v, sa.ClauseElement)
            name = key if isinstance(key, str) else key.name
            values[name] = self._stored(table.c[name], self.eval.value(v, env) if is_sql else v)
        self._set(table, row, values)
        _check_row(table, row)
        self.cursor.rowcount += 1
        self._returning(stmt, row)

    @staticmethod
    def _server_default(c: Any) -> Any:
        if c.server_default is None:
            return None
        arg = c.server_default.arg
        if isinstance(arg, functions.now):
            return datetime.now(UTC)
        text = str(getattr(arg, "text", arg))
        if text in ("now()", "CURRENT_TIMESTAMP"):
            return datetime.now(UTC)
        if text in ("true", "false"):
            return text == "true"
        text = text.strip("'")
        return int(text) if isinstance(c.type, sa.Integer) else text

    def _matching(self, stmt: Any, final: Any) -> list[Row]:
        where = (final if final is not None else stmt)._where_criteria
        return [
            r
            for r in _store().of(stmt.table)
            if all(self.eval.value(w, {stmt.table.name: r}) is True for w in where)
        ]

    def _set(self, table: Any, row: Row, values: Row) -> None:
        old = {k: row[k] for k in values}
        row.update(values)
        self.conn.undo.append(lambda: row.update(old))

    def _update(self, stmt: Update, final: Any) -> None:
        table: Any = stmt.table
        given = self.compiled.compile_state._dict_parameters or {}
        hits = self._matching(stmt, final)
        for row in hits:
            values: Row = {}
            for c in table.columns:
                if c.key in self.params:
                    values[c.name] = self._stored(c, self.params[c.key])
                elif (v := given.get(c, given.get(c.key, _MISSING))) is not _MISSING:
                    is_sql = isinstance(v, sa.ClauseElement)
                    new = self.eval.value(v, {table.name: row}) if is_sql else v
                    values[c.name] = self._stored(c, new)
            self._set(table, row, values)
            self._returning(stmt, row)
        for row in hits:
            _check_row(table, row)
        self.cursor.rowcount += len(hits)

    def _delete(self, stmt: Delete, final: Any) -> None:
        hits = self._matching(stmt, final)
        for row in hits:
            self._returning(stmt, row)
        self._remove(stmt.table, hits)
        self.cursor.rowcount += len(hits)

    def _remove(self, table: Any, hits: list[Row]) -> None:
        """删掉这些行和级联的。外键在整条语句删完时才查。"""
        rows = _store().of(table)
        for row in hits:
            i = next((i for i, r in enumerate(rows) if r is row), None)
            if i is None:
                continue  # 级联时已经删了
            rows.pop(i)
            self.conn.undo.append(lambda i=i, row=row: rows.insert(i, row))
        for other, fk in _referring(table):
            remote = [e.column.name for e in fk.elements]
            gone = [[r[n] for n in remote] for r in hits]
            local = [c.name for c in fk.columns]
            refs = [r for r in _store().of(other) if [r[n] for n in local] in gone]
            rule = (fk.ondelete or "").upper()
            if rule == "CASCADE":
                if refs:
                    self._remove(other, refs)
            elif rule.startswith("SET NULL"):
                for r in refs:
                    self._set(other, r, dict.fromkeys(local))
            elif refs:
                raise IntegrityError(f"{other.name} 还引用着 {table.name}（{fk.name}）")


_MISSING = object()


def _drop(rows: list[Row], row: Row) -> None:
    rows[:] = [r for r in rows if r is not row]


# ───────────────────────────── 查询和表达式


def _like(value: Any, pattern: Any, *, ignore_case: bool = False) -> bool:
    regex = "".join(".*" if c == "%" else "." if c == "_" else re.escape(c) for c in str(pattern))
    return bool(re.fullmatch(regex, str(value), re.S | (re.I if ignore_case else 0)))


def _dig(value: Any, path: Any, *, as_text: bool) -> Any:
    """JSON 里取一个值：-> 和 ->>。"""
    for key in path if isinstance(path, list | tuple) else [path]:
        if isinstance(value, dict):
            value = value.get(str(key))
        elif isinstance(value, list) and isinstance(key, int):
            value = value[key] if -len(value) <= key < len(value) else None
        else:
            return None
    if not as_text or value is None or isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _json_contains(whole: Any, part: Any) -> bool:
    """JSONB 的 @>。"""
    if isinstance(whole, dict) and isinstance(part, dict):
        return all(k in whole and _json_contains(whole[k], v) for k, v in part.items())
    if isinstance(whole, list) and isinstance(part, list):
        return all(any(_json_contains(w, p) for w in whole) for p in part)
    return bool(whole == part)


def _date_trunc(unit: str, value: datetime) -> datetime:
    if unit != "day":
        raise NotImplementedError(f"date_trunc：{unit}")
    return value.replace(hour=0, minute=0, second=0, microsecond=0)


def _starts(value: Any, part: Any, escape: str | None) -> bool:
    text = str(part)
    if escape:
        text = re.sub(re.escape(escape) + "(.)", r"\1", text)
    return value is not None and str(value).startswith(text)


def _contains(value: Any, part: Any, escape: str | None) -> bool:
    text = str(part)
    if escape:
        text = re.sub(re.escape(escape) + "(.)", r"\1", text)
    return text.lower() in str(value).lower()


_COMPARE: dict[Any, Callable[[Any, Any], Any]] = {
    operators.eq: operator.eq,
    operators.ne: operator.ne,
    operators.lt: operator.lt,
    operators.le: operator.le,
    operators.gt: operator.gt,
    operators.ge: operator.ge,
    operators.add: operator.add,
    operators.sub: operator.sub,
    operators.concat_op: lambda a, b: f"{a}{b}",
    operators.like_op: _like,
    operators.not_like_op: lambda a, b: not _like(a, b),
    operators.ilike_op: lambda a, b: _like(a, b, ignore_case=True),
}

_FUNCTIONS: dict[str, Callable[..., Any]] = {
    "coalesce": lambda *a: next((x for x in a if x is not None), None),
    "greatest": lambda *a: max((x for x in a if x is not None), default=None),
    "lower": lambda s: None if s is None else s.lower(),
    "concat": lambda *a: "".join(str(x) for x in a if x is not None),
    "substr": lambda s, start, n=None: s[start - 1 :][: n if n is not None else None],
    "length": len,
    "now": lambda: datetime.now(UTC),
    "date_trunc": _date_trunc,
    # 用例一个接一个跑，事务级的锁总是拿得到
    "pg_try_advisory_xact_lock": lambda *_: True,
    "pg_advisory_xact_lock": lambda *_: None,
    "jsonb_array_elements": lambda items: items or [],
    "jsonb_array_elements_text": lambda items: items or [],
}
_AGGREGATES = {"count", "max", "min", "sum"}


class _Desc:
    """倒序排的键。"""

    def __init__(self, key: Any) -> None:
        self.key = key

    def __lt__(self, other: _Desc) -> bool:
        return other.key < self.key

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Desc) and self.key == other.key


def _sortable(value: Any) -> Any:
    """空值排在最后（倒序时在最前），和 PostgreSQL 一样。"""
    return (
        (value is None, str(value) if isinstance(value, UUID) else value or 0)
        if (value is None or not isinstance(value, str))
        else (False, value)
    )


class _Eval:
    def __init__(self, binds: dict[str, Any], params: dict[str, Any]) -> None:
        self.binds = binds
        self.params = params
        #: 递归的 WITH 正在算的那一轮
        self.ctes: dict[str, list[tuple[Any, ...]]] = {}

    # ── 查询

    def select(self, stmt: Any, outer: Env) -> list[tuple[Any, ...]]:
        if isinstance(stmt, selectable.SelectStatementGrouping | elements.Grouping):
            return self.select(stmt.element, outer)
        if isinstance(stmt, sa.CompoundSelect):
            return self._compound(stmt, outer)
        if not isinstance(stmt, sa.Select):
            raise NotImplementedError(f"查询：{type(stmt).__name__}")
        envs: list[Env] = [dict(outer)]
        sources = stmt.get_final_froms()
        # 子查询里出现外层的表 = 关联到外层那一行；全都是外层的表时就是自己另查一遍
        own = [s for s in sources if isinstance(s, sa.Join) or s.name not in outer]
        for source in own or sources:
            envs = [e | s for e in envs for s in self._source(source, e)]
        envs = [e for e in envs if all(self.value(w, e) is True for w in stmt._where_criteria)]
        columns = list(stmt._all_selected_columns)
        groups = list(stmt._group_by_clauses)
        if groups or any(self._aggregates(c) for c in columns):
            rows = self._grouped(stmt, columns, groups, envs, outer)
        else:
            rows = [
                (tuple(self.value(c, e) for c in columns), self._order_key(stmt, e)) for e in envs
            ]
        if stmt._distinct:
            first: dict[Any, Any] = {}
            for r in rows:
                first.setdefault(_hashable(r[0]), r)
            rows = list(first.values())
        if stmt._order_by_clauses:
            rows.sort(key=lambda r: r[1])
        out = [r[0] for r in rows]
        if stmt._offset_clause is not None:
            out = out[self.value(stmt._offset_clause, {}) :]
        if stmt._limit_clause is not None:
            out = out[: self.value(stmt._limit_clause, {})]
        return out

    def _compound(self, stmt: Any, outer: Env) -> list[tuple[Any, ...]]:
        parts = [self.select(s, outer) for s in stmt.selects]
        kind = stmt.keyword.name
        if kind == "UNION_ALL":
            out = [r for part in parts for r in part]
        elif kind == "UNION":
            out = list(dict.fromkeys(r for part in parts for r in part))
        else:
            raise NotImplementedError(f"查询：{kind}")
        if stmt._order_by_clauses:
            names = [c.key for c in stmt.selected_columns]
            table = next(iter(stmt.selected_columns)).table
            at = getattr(table, "name", None)
            out.sort(key=lambda r: self._order_key(stmt, {at: dict(zip(names, r, strict=True))}))  # type: ignore[dict-item]
        if stmt._limit_clause is not None or stmt._offset_clause is not None:
            raise NotImplementedError("并集的分页")
        return out

    def _cte(self, cte: Any) -> list[tuple[Any, ...]]:
        """WITH 的一段；递归的反复算到没有新行。"""
        if cte.name in self.ctes:
            return self.ctes[cte.name]
        if not cte.recursive:
            return self.select(cte.element, {})
        first, *more = cte.element.selects
        out = dict.fromkeys(self.select(first, {}))
        fresh = list(out)
        while fresh:
            self.ctes[cte.name] = fresh
            found = [r for s in more for r in self.select(s, {})]
            fresh = [r for r in dict.fromkeys(found) if r not in out]
            out |= dict.fromkeys(fresh)
        self.ctes.pop(cte.name, None)
        return list(out)

    def _grouped(
        self, stmt: Any, columns: list[Any], groups: list[Any], envs: list[Env], outer: Env
    ) -> list[tuple[tuple[Any, ...], Any]]:
        parts: dict[Any, list[Env]] = {}
        for e in envs:
            parts.setdefault(tuple(self.value(g, e) for g in groups), []).append(e)
        if not groups and not parts:
            parts[()] = []
        out = []
        for members in parts.values():
            first = members[0] if members else dict(outer)
            if all(self.value(h, first, members) is True for h in stmt._having_criteria):
                values = tuple(self.value(c, first, members) for c in columns)
                out.append((values, self._order_key(stmt, first, members)))
        return out

    def _order_key(self, stmt: Any, env: Env, group: list[Env] | None = None) -> list[Any]:
        keys = []
        for clause in stmt._order_by_clauses:
            desc, nulls = False, None
            while True:
                if isinstance(clause, elements.UnaryExpression) and clause.modifier in (
                    operators.nulls_first_op,
                    operators.nulls_last_op,
                ):
                    nulls = clause.modifier is operators.nulls_last_op
                    clause = clause.element
                elif isinstance(clause, elements._label_reference | elements.Grouping):
                    clause = clause.element
                elif isinstance(clause, elements.UnaryExpression) and clause.modifier in (
                    operators.desc_op,
                    operators.asc_op,
                ):
                    desc = clause.modifier is operators.desc_op
                    clause = clause.element
                else:
                    break
            value = self.value(clause, env, group)
            if nulls is not None:
                keys.append((value is None) == nulls)
            key = _sortable(value)
            keys.append(_Desc(key) if desc else key)
        return keys

    def _source(self, source: Any, outer: Env) -> list[Env]:
        if isinstance(source, sa.Join):
            if isinstance(source.right, sa.TableValuedAlias):
                # 函数的参数取自左边那一行：一行一行展开
                return [
                    left | r
                    for left in self._source(source.left, outer)
                    for r in self._source(source.right, outer | left)
                    if self.value(source.onclause, outer | left | r) is True
                ]
            right = self._source(source.right, outer)
            near = self._index(source, right)
            out: list[Env] = []
            for left in self._source(source.left, outer):
                both = [left | r for r in near(left)]
                hits = [e for e in both if self.value(source.onclause, outer | e) is True]
                if not hits and source.isouter:
                    hits = [left | dict.fromkeys(self._leaves(source.right))]
                out += hits
            return out
        if isinstance(source, sa.Table):
            return [{source.name: r} for r in _store().of(source)]
        names = [c.key for c in source.c]
        if isinstance(source, sa.CTE):
            return [{source.name: dict(zip(names, r, strict=True))} for r in self._cte(source)]
        inner = source.element
        if isinstance(inner, sa.Table):
            return [{source.name: r} for r in _store().of(inner)]
        if isinstance(source, sa.TableValuedAlias):
            while isinstance(inner, sa.TableValuedAlias | selectable.FromGrouping):
                inner = inner.element
            return [{source.name: {names[0]: v}} for v in self.value(inner, outer)]
        return [{source.name: dict(zip(names, r, strict=True))} for r in self.select(inner, {})]

    def _index(self, source: Any, right: list[Env]) -> Callable[[Env], list[Env]]:
        """「左列 = 右列」的连接先按右列分好组，不用两两比。返回：左边一行 → 右边哪些行。"""
        on = source.onclause
        names = set(self._leaves(source.right))
        for part in on.clauses if isinstance(on, elements.BooleanClauseList) else [on]:
            if not (
                isinstance(part, elements.BinaryExpression)
                and part.operator is operators.eq
                and isinstance(part.left, elements.ColumnClause)
                and isinstance(part.right, elements.ColumnClause)
            ) or (isinstance(on, elements.BooleanClauseList) and on.operator is operators.or_):
                continue
            a, b = part.left, part.right
            if a.table.name in names:
                a, b = b, a
            if a.table.name in names or b.table.name not in names:
                continue
            groups: dict[Any, list[Env]] = {}
            for r in right:
                groups.setdefault(self.value(b, r), []).append(r)
            return lambda left, a=a: groups.get(self.value(a, left), [])  # type: ignore[misc]
        return lambda _left: right

    def _leaves(self, source: Any) -> list[str]:
        if isinstance(source, sa.Join):
            return self._leaves(source.left) + self._leaves(source.right)
        return [source.name]

    # ── 表达式

    def _bound(self, e: Any) -> Any:
        """这次执行时的参数值。★ 语句会被缓存复用，写在语句里的是第一次的值，不能拿来用。"""
        if e.key not in self.binds:
            raise NotImplementedError(f"找不到参数 {e.key}")
        return self.binds[e.key]

    @staticmethod
    def _aggregates(e: Any) -> bool:
        stop = {"stop_on": set()}
        if isinstance(e, selectable.ScalarSelect | sa.Column):
            return False
        return any(
            isinstance(x, functions.FunctionElement) and x.name in _AGGREGATES
            for x in sa.sql.visitors.iterate(e, stop)
        )

    def value(self, e: Any, env: Env, group: list[Env] | None = None) -> Any:
        def sub(x: Any) -> Any:
            return self.value(x, env, group)

        match e:
            case elements.BindParameter():
                return _typed(e.type, _plain_bind(self._bound(e)))
            case elements.Null():
                return None
            case elements.True_():
                return True
            case elements.False_():
                return False
            case elements.Label() | elements.Grouping():
                return sub(e.element)
            case elements.TypeCoerce():
                return sub(e.typed_expression)
            case elements.Cast():
                v = sub(e.clause)
                if isinstance(v, bool):
                    v = str(v).lower() if isinstance(e.type, sa.String) else v
                return None if v is None else str(v) if isinstance(e.type, sa.String) else v
            case elements.Tuple() | elements.ClauseList():
                return tuple(sub(c) for c in e.clauses)
            case elements.ColumnClause() if e.is_literal:
                return 1 if e.name == "*" else compile_text(e.name)({})
            case elements.ColumnClause():
                row = env[e.table.name]
                return None if row is None else row[e.key if e.key in row else e.name]
            case elements.BooleanClauseList() | elements.ExpressionClauseList() if e.operator in (
                operators.and_,
                operators.or_,
            ):
                return self._boolean(e.operator, [sub(c) for c in e.clauses])
            case elements.BinaryExpression():
                return self._binary(e, env, group)
            case selectable.Exists():
                inner = e.element
                while isinstance(inner, elements.Grouping | selectable.ScalarSelect):
                    inner = inner.element
                return bool(self.select(inner, env))
            case elements.UnaryExpression() if e.operator in (operators.inv, operators.is_false):
                v = sub(e.element)
                return None if v is None else not v
            case elements.UnaryExpression() if e.operator is operators.is_true:
                return sub(e.element)
            case elements.UnaryExpression() if e.operator is operators.distinct_op:
                return sub(e.element)
            case elements.Case():
                for condition, result in e.whens:
                    if sub(condition) is True:
                        return sub(result)
                return sub(e.else_) if e.else_ is not None else None
            case selectable.ScalarSelect():
                rows = self.select(e.element, env)
                return rows[0][0] if rows else None
            case elements.FunctionFilter():
                assert group is not None
                kept = [g for g in group if self.value(e.criterion, g) is True]
                return self.value(e.func, env, kept)
            case functions.FunctionElement() if e.name in _AGGREGATES:
                return self._aggregate(e, group)
            case functions.FunctionElement() if e.name in _FUNCTIONS:
                return _FUNCTIONS[e.name](*[sub(a) for a in e.clauses])
        raise NotImplementedError(f"表达式 {type(e).__name__}：{e}")

    @staticmethod
    def _boolean(op: Any, values: list[Any]) -> Any:
        """SQL 的三值逻辑：空值既不真也不假。"""
        decisive = op is operators.or_
        if any(v is decisive for v in values):
            return decisive
        return None if None in values else not decisive

    def _binary(self, e: Any, env: Env, group: list[Env] | None) -> Any:
        left = self.value(e.left, env, group)
        if e.operator in (operators.in_op, operators.not_in_op):
            if left is None:
                return None
            return (left in self._members(e.right, env)) == (e.operator is operators.in_op)
        if e.operator is operators.between_op:
            low, high = (self.value(c, env, group) for c in e.right.clauses)
            return None if None in (left, low, high) else low <= left <= high
        right = self.value(e.right, env, group)
        if e.operator in (operators.is_, operators.is_not):
            return (left == right) == (e.operator is operators.is_)
        if left is None or right is None:
            return None
        if e.operator is operators.icontains_op:
            return _contains(left, right, e.modifiers.get("escape"))
        if e.operator in (json_getitem_op, json_path_getitem_op):
            return _dig(left, right, as_text=isinstance(e.type, sa.String))
        if isinstance(e.operator, operators.custom_op):
            sign = e.operator.opstring
            if sign == "->>":
                return _dig(left, right, as_text=True)
            if sign == "@>":
                return _json_contains(left, right)
        if e.operator is operators.contains_op and isinstance(left, list | dict):
            return _json_contains(left, right)
        if e.operator is operators.startswith_op:
            return _starts(left, right, e.modifiers.get("escape"))
        if e.operator not in _COMPARE:
            raise NotImplementedError(f"运算 {e.operator}：{e}")
        return _COMPARE[e.operator](left, right)

    def _members(self, right: Any, env: Env) -> list[Any]:
        while isinstance(right, elements.Grouping | selectable.ScalarSelect):
            right = right.element
        if isinstance(right, elements.BindParameter):
            return [
                tuple(_plain(x) for x in v)
                if isinstance(v, tuple | list)
                else _typed(right.type, _plain(v))
                for v in self._bound(right)
            ]
        if isinstance(right, elements.ClauseList):
            return [self.value(c, env) for c in right.clauses]
        if isinstance(right, sa.Subquery):
            right = right.element
        return [r[0] if len(r) == 1 else r for r in self.select(right, env)]

    def _aggregate(self, e: Any, group: list[Env] | None) -> Any:
        assert group is not None, "聚合函数不在分组里"
        args: Iterable[Any] = list(e.clauses)
        if e.name == "count" and (not args or str(next(iter(args))) == "*"):
            return len(group)
        arg = next(iter(args))
        # DISTINCT 两种写法：x.distinct()、func.distinct(x)，到 SQL 里是同一句
        unique = isinstance(arg, elements.UnaryExpression) and arg.operator is operators.distinct_op
        if isinstance(arg, sa.func.distinct().__class__) and arg.name == "distinct":
            unique, arg = True, next(iter(arg.clauses))
        values = [v for g in group if (v := self.value(arg, g)) is not None]
        if unique:
            values = list({_hashable(v): v for v in values}.values())
        if e.name == "count":
            return len(values)
        return {"max": max, "min": min, "sum": sum}[e.name](values) if values else None


def _typed(kind: Any, value: Any) -> Any:
    """asyncpg 收到字符串写法的 uuid 会自己转。"""
    return UUID(value) if isinstance(kind, sa.Uuid) and isinstance(value, str) else value


def _plain_bind(value: Any) -> Any:
    return value.value if isinstance(value, Enum) else value
