"""PostgreSQL（asyncpg）：只读事务 + statement_timeout，$1 参数，to_char / date_trunc，
pg_catalog 读注释，has_*_privilege 查账号能不能写。"""

from __future__ import annotations

import asyncio
import re
import ssl
from collections.abc import AsyncIterator, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

import asyncpg

from ..model import ConnectionSpec, DbKind, SslMode
from .base import ColumnInfo, DbError, DbErrorKind, Dialect, Rows, SqlWriter, TableInfo

__all__ = ["PostgresDialect"]

_BUCKET = {
    "day": "to_char({c}, 'YYYY-MM-DD')",
    "week": "to_char(date_trunc('week', {c}), 'YYYY-MM-DD')",
    "month": "to_char({c}, 'YYYY-MM')",
    "quarter": "to_char({c}, 'YYYY-\"Q\"Q')",
    "year": "to_char({c}, 'YYYY')",
}


class _Writer(SqlWriter):
    def quote(self, name: str) -> str:
        return '"' + name.replace('"', '""') + '"'

    def param(self, value: Any) -> str:
        self.params.append(value)
        return f"${len(self.params)}"

    def time_bucket(self, col: str, grain: str) -> str:
        return _BUCKET[grain].format(c=col)

    def to_float(self, expr: str) -> str:
        return f"CAST({expr} AS DOUBLE PRECISION)"

    def date_param(self, value: Any) -> str:
        return f"CAST({self.param(value)} AS DATE)"

    def in_values(self, col: str, values: Sequence[Any]) -> str:
        # 一个数组参数：值再多也是一个占位符；数组的元素类型按列推断（值已按列类型转好）
        return f"{col} = ANY({self.param(list(values))})"

    def literal_text(self, text: str) -> str:
        return "'" + text.replace("'", "''") + "'"


class _Session:
    def __init__(self, conn: asyncpg.Connection) -> None:
        self.conn = conn

    async def fetch(self, sql: str, params: Sequence[Any]) -> Rows:
        try:
            stmt = await self.conn.prepare(sql)
            records = await stmt.fetch(*params)
        except Exception as exc:
            raise _translate(exc) from exc
        return Rows([a.name for a in stmt.get_attributes()], [tuple(r) for r in records])


class _Pool:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    @asynccontextmanager
    async def acquire(self) -> AsyncIterator[_Session]:
        try:
            conn = await self._pool.acquire()
        except Exception as exc:
            raise _translate(exc) from exc
        try:
            yield _Session(conn)
        finally:
            await self._pool.release(conn)

    async def close(self) -> None:
        try:
            await asyncio.wait_for(self._pool.close(), timeout=5)
        except Exception:
            self._pool.terminate()


def _ssl(mode: SslMode) -> ssl.SSLContext | bool:
    if mode is SslMode.DISABLE:
        return False
    ctx = ssl.create_default_context()
    # ★ 按检查过的 IP 直连，没法校验主机名：只加密，不校验证书
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _kwargs(ip: str, spec: ConnectionSpec, password: str) -> dict[str, Any]:
    return {
        "host": ip,
        "port": spec.port,
        "user": spec.account,
        "password": password,
        "database": spec.database,
        "ssl": _ssl(spec.ssl_mode),
        "server_settings": {"application_name": "atlas-report"},
        # 结果只读一次，不用语句缓存（不同的图 SQL 都不一样）
        "statement_cache_size": 0,
    }


class PostgresDialect(Dialect):
    kind = DbKind.POSTGRESQL
    read_only_txn = True

    async def connect(
        self, ip: str, spec: ConnectionSpec, password: str, *, timeout: float
    ) -> AbstractAsyncContextManager[_Session]:
        @asynccontextmanager
        async def _cm() -> AsyncIterator[_Session]:
            try:
                conn = await asyncpg.connect(**_kwargs(ip, spec, password), timeout=timeout)
            except Exception as exc:
                raise _translate(exc) from exc
            try:
                yield _Session(conn)
            finally:
                await conn.close(timeout=5)

        return _cm()

    async def open_pool(
        self, ip: str, spec: ConnectionSpec, password: str, *, max_size: int, timeout: float
    ) -> _Pool:
        try:
            pool = await asyncpg.create_pool(
                **_kwargs(ip, spec, password),
                min_size=0,
                max_size=max_size,
                timeout=timeout,
                max_inactive_connection_lifetime=300,
            )
        except Exception as exc:
            raise _translate(exc) from exc
        return _Pool(pool)

    async def run(self, session: Any, sql: str, params: Sequence[Any], *, timeout_s: int) -> Rows:
        conn: asyncpg.Connection = session.conn
        try:
            async with conn.transaction(readonly=True):
                await conn.execute(f"SET LOCAL statement_timeout = {int(timeout_s) * 1000}")
                return await session.fetch(sql, params)
        except DbError:
            raise
        except Exception as exc:
            raise _translate(exc) from exc

    async def version(self, session: Any) -> str:
        rows = await session.fetch("SELECT current_setting('server_version')", ())
        raw = str(rows.rows[0][0]) if rows.rows else ""
        return f"PostgreSQL {raw.split(' ')[0]}".strip()

    async def tables(self, session: Any, spec: ConnectionSpec) -> list[TableInfo]:
        rows = await session.fetch(
            """
            SELECT c.relname, COALESCE(obj_description(c.oid, 'pg_class'), ''),
                   GREATEST(c.reltuples, -1)::bigint
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = $1 AND c.relkind IN ('r', 'v', 'm', 'p', 'f')
              AND has_table_privilege(c.oid, 'SELECT')
            ORDER BY c.relname
            """,
            (spec.schema or "public",),
        )
        return [
            TableInfo(str(n), str(c or ""), int(r) if r is not None and r >= 0 else None)
            for n, c, r in rows.rows
        ]

    async def columns(self, session: Any, spec: ConnectionSpec, table: str) -> list[ColumnInfo]:
        rows = await session.fetch(
            """
            SELECT a.attname, format_type(a.atttypid, a.atttypmod),
                   COALESCE(col_description(a.attrelid, a.attnum), '')
            FROM pg_attribute a
            JOIN pg_class c ON c.oid = a.attrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = $1 AND c.relname = $2 AND a.attnum > 0 AND NOT a.attisdropped
            ORDER BY a.attnum
            """,
            (spec.schema or "public", table),
        )
        return [ColumnInfo(str(n), str(t), str(c or "")) for n, t, c in rows.rows]

    async def can_write(self, session: Any, spec: ConnectionSpec) -> bool:
        rows = await session.fetch(
            """
            SELECT COALESCE((SELECT rolsuper FROM pg_roles WHERE rolname = current_user), false)
                OR has_database_privilege(current_database(), 'CREATE')
                OR has_schema_privilege($1, 'CREATE')
                OR EXISTS (
                    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = $1 AND c.relkind IN ('r', 'p')
                      AND (has_table_privilege(c.oid, 'INSERT')
                           OR has_table_privilege(c.oid, 'UPDATE')
                           OR has_table_privilege(c.oid, 'DELETE'))
                )
            """,
            (spec.schema or "public",),
        )
        return bool(rows.rows and rows.rows[0][0])

    def writer(self) -> SqlWriter:
        return _Writer()

    def table_ref(self, spec: ConnectionSpec, table: str) -> str:
        w = _Writer()
        return f"{w.quote(spec.schema)}.{w.quote(table)}" if spec.schema else w.quote(table)


_UNDEFINED_COLUMN = re.compile(r'column "?([^"\s]+)"? does not exist')


def _translate(exc: BaseException) -> DbError:
    if isinstance(exc, DbError):
        return exc
    msg = str(exc) or exc.__class__.__name__
    if isinstance(
        exc,
        asyncpg.InvalidPasswordError | asyncpg.InvalidAuthorizationSpecificationError,
    ):
        return DbError(DbErrorKind.AUTH_FAILED, "账号或密码不对")
    if isinstance(exc, asyncpg.InvalidCatalogNameError):
        return DbError(DbErrorKind.NO_DATABASE, f"库不存在：{msg}")
    if isinstance(exc, asyncpg.QueryCanceledError):
        return DbError(DbErrorKind.TIMEOUT, "查询超时，库停下了这次查询")
    if isinstance(exc, asyncpg.UndefinedColumnError):
        m = _UNDEFINED_COLUMN.search(msg)
        col = m.group(1).split(".")[-1] if m else None
        return DbError(DbErrorKind.MISSING_COLUMN, f"字段不存在：{msg}", column=col)
    if isinstance(exc, asyncpg.UndefinedTableError):
        return DbError(DbErrorKind.MISSING_TABLE, f"表不存在：{msg}")
    if isinstance(
        exc,
        OSError
        | TimeoutError
        | asyncio.TimeoutError
        | asyncpg.CannotConnectNowError
        | asyncpg.ConnectionDoesNotExistError
        | asyncpg.TooManyConnectionsError,
    ):
        return DbError(DbErrorKind.UNREACHABLE, f"连不上：{msg}")
    if isinstance(exc, asyncpg.PostgresError):
        return DbError(DbErrorKind.FAILED, f"查询失败：{msg}")
    return DbError(DbErrorKind.UNREACHABLE, f"连不上：{msg}")
