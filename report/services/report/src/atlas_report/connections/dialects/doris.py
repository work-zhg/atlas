"""Apache Doris（aiomysql，MySQL 协议连 FE 的查询端口）：没有只读事务，
每次查询前 SET query_timeout；
%s 参数（驱动转义，不由我们拼）；DATE_FORMAT；information_schema 读注释；
SHOW GRANTS 查账号能不能写。

★ 驱动会对整条语句做一次 % 格式化（总是传参数元组），所以语句里写死的 % 一律写成 %%。
"""

from __future__ import annotations

import asyncio
import re
import ssl
from collections.abc import AsyncIterator, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

import aiomysql
import pymysql

from ..model import ConnectionSpec, DbKind, SslMode
from .base import ColumnInfo, DbError, DbErrorKind, Dialect, Rows, SqlWriter, TableInfo

__all__ = ["DorisDialect"]

_BUCKET = {
    "day": "DATE_FORMAT({c}, '%%Y-%%m-%%d')",
    "week": "DATE_FORMAT(DATE_SUB({c}, INTERVAL WEEKDAY({c}) DAY), '%%Y-%%m-%%d')",
    "month": "DATE_FORMAT({c}, '%%Y-%%m')",
    "quarter": "CONCAT(YEAR({c}), '-Q', QUARTER({c}))",
    "year": "DATE_FORMAT({c}, '%%Y')",
}

#: 有其中任何一项就算账号能写（只提醒）
_WRITE_PRIVS = ("LOAD_PRIV", "ALTER_PRIV", "CREATE_PRIV", "DROP_PRIV", "ADMIN_PRIV", "NODE_PRIV")


class _Writer(SqlWriter):
    def quote(self, name: str) -> str:
        return "`" + name.replace("`", "``").replace("%", "%%") + "`"

    def param(self, value: Any) -> str:
        self.params.append(value)
        return "%s"

    def time_bucket(self, col: str, grain: str) -> str:
        return _BUCKET[grain].format(c=col)

    def to_float(self, expr: str) -> str:
        return f"CAST({expr} AS DOUBLE)"

    def date_param(self, value: Any) -> str:
        return f"CAST({self.param(value)} AS DATE)"

    def in_values(self, col: str, values: Sequence[Any]) -> str:
        return f"{col} IN ({', '.join(self.param(v) for v in values)})"

    def literal_text(self, text: str) -> str:
        return "'" + text.replace("\\", "\\\\").replace("'", "''").replace("%", "%%") + "'"


class _Session:
    def __init__(self, conn: aiomysql.Connection) -> None:
        self.conn = conn

    async def fetch(self, sql: str, params: Sequence[Any]) -> Rows:
        try:
            async with self.conn.cursor() as cur:
                await cur.execute(sql, tuple(params))
                records = await cur.fetchall()
                cols = [d[0] for d in cur.description or ()]
        except Exception as exc:
            raise _translate(exc) from exc
        return Rows(cols, [tuple(r) for r in records or ()])


class _Pool:
    def __init__(self, pool: aiomysql.Pool) -> None:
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
            self._pool.release(conn)

    async def close(self) -> None:
        self._pool.close()
        try:
            await asyncio.wait_for(self._pool.wait_closed(), timeout=5)
        except Exception:
            self._pool.terminate()


def _kwargs(ip: str, spec: ConnectionSpec, password: str, timeout: float) -> dict[str, Any]:
    kw: dict[str, Any] = {
        "host": ip,
        "port": spec.port,
        "user": spec.account,
        "password": password,
        "db": spec.database,
        "connect_timeout": timeout,
        "autocommit": True,
        "charset": "utf8mb4",
    }
    if spec.ssl_mode is SslMode.REQUIRE:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        kw["ssl"] = ctx
    return kw


class DorisDialect(Dialect):
    kind = DbKind.DORIS
    read_only_txn = False

    async def connect(
        self, ip: str, spec: ConnectionSpec, password: str, *, timeout: float
    ) -> AbstractAsyncContextManager[_Session]:
        @asynccontextmanager
        async def _cm() -> AsyncIterator[_Session]:
            try:
                conn = await asyncio.wait_for(
                    aiomysql.connect(**_kwargs(ip, spec, password, timeout)), timeout + 1
                )
            except Exception as exc:
                raise _translate(exc) from exc
            try:
                yield _Session(conn)
            finally:
                conn.close()

        return _cm()

    async def open_pool(
        self, ip: str, spec: ConnectionSpec, password: str, *, max_size: int, timeout: float
    ) -> _Pool:
        try:
            pool = await aiomysql.create_pool(
                minsize=0,
                maxsize=max_size,
                pool_recycle=300,
                **_kwargs(ip, spec, password, timeout),
            )
        except Exception as exc:
            raise _translate(exc) from exc
        return _Pool(pool)

    async def run(self, session: Any, sql: str, params: Sequence[Any], *, timeout_s: int) -> Rows:
        # ★ Doris 没有只读事务：靠只读账号，加上这里只发平台生成的 SELECT
        await session.fetch(f"SET query_timeout = {int(timeout_s)}", ())
        return await session.fetch(sql, params)

    async def version(self, session: Any) -> str:
        try:
            rows = await session.fetch("SELECT @@version_comment", ())
            raw = str(rows.rows[0][0]) if rows.rows else ""
        except DbError:
            raw = ""
        m = re.search(r"doris-(\d+(?:\.\d+)+)", raw, re.IGNORECASE)
        if m:
            return f"Doris {m.group(1)}"
        return f"Doris（{raw}）" if raw else "Doris"

    async def tables(self, session: Any, spec: ConnectionSpec) -> list[TableInfo]:
        rows = await session.fetch(
            "SELECT TABLE_NAME, COALESCE(TABLE_COMMENT, ''), TABLE_ROWS "
            "FROM information_schema.tables WHERE TABLE_SCHEMA = %s ORDER BY TABLE_NAME",
            (spec.database,),
        )
        return [
            TableInfo(str(n), str(c or ""), int(r) if r is not None else None)
            for n, c, r in rows.rows
        ]

    async def columns(self, session: Any, spec: ConnectionSpec, table: str) -> list[ColumnInfo]:
        rows = await session.fetch(
            "SELECT COLUMN_NAME, COLUMN_TYPE, COALESCE(COLUMN_COMMENT, '') "
            "FROM information_schema.columns WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s "
            "ORDER BY ORDINAL_POSITION",
            (spec.database, table),
        )
        return [ColumnInfo(str(n), str(t), str(c or "")) for n, t, c in rows.rows]

    async def can_write(self, session: Any, spec: ConnectionSpec) -> bool:
        try:
            rows = await session.fetch("SHOW GRANTS", ())
        except DbError:
            return False
        text = " ".join(str(v) for row in rows.rows for v in row if v is not None).upper()
        return any(p in text for p in _WRITE_PRIVS)

    def writer(self) -> SqlWriter:
        return _Writer()

    def table_ref(self, spec: ConnectionSpec, table: str) -> str:
        return _Writer().quote(table)


_UNKNOWN_COLUMN = re.compile(r"Unknown column '([^']+)'", re.IGNORECASE)


def _translate(exc: BaseException) -> DbError:
    if isinstance(exc, DbError):
        return exc
    code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else None
    msg = str(exc.args[1]) if len(exc.args) > 1 else str(exc) or exc.__class__.__name__
    if code in (1044, 1045):
        return DbError(DbErrorKind.AUTH_FAILED, "账号或密码不对")
    if code == 1049:
        return DbError(DbErrorKind.NO_DATABASE, f"库不存在：{msg}")
    m = _UNKNOWN_COLUMN.search(msg)
    if code == 1054 or m:
        col = m.group(1).split(".")[-1] if m else None
        return DbError(DbErrorKind.MISSING_COLUMN, f"字段不存在：{msg}", column=col)
    if code == 1146 or re.search(r"Unknown table|does not exist", msg, re.IGNORECASE):
        return DbError(DbErrorKind.MISSING_TABLE, f"表不存在：{msg}")
    if "timeout" in msg.lower() and code not in (2003, 2005, 2013):
        return DbError(DbErrorKind.TIMEOUT, "查询超时，库停下了这次查询")
    if code in (2003, 2005, 2006, 2013) or isinstance(
        exc, OSError | TimeoutError | asyncio.TimeoutError
    ):
        return DbError(DbErrorKind.UNREACHABLE, f"连不上：{msg}")
    if isinstance(exc, pymysql.err.MySQLError):
        return DbError(DbErrorKind.FAILED, f"查询失败：{msg}")
    return DbError(DbErrorKind.UNREACHABLE, f"连不上：{msg}")
