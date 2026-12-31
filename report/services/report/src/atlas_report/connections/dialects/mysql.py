from __future__ import annotations

import asyncio
import re
import ssl
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any, ClassVar

import aiomysql
import pymysql
from pymysql.constants import FIELD_TYPE

from ...i18n import t
from ..model import ConnectionSpec, SslMode
from .base import ColumnInfo, DbError, DbErrorKind, Dialect, Rows, SqlWriter, TableInfo

__all__ = ["MySqlProtocolDialect", "MySqlWriter"]

BUCKETS = {
    "day": "DATE_FORMAT({c}, '%%Y-%%m-%%d')",
    "week": "DATE_FORMAT(DATE_SUB({c}, INTERVAL WEEKDAY({c}) DAY), '%%Y-%%m-%%d')",
    "month": "DATE_FORMAT({c}, '%%Y-%%m')",
    "quarter": "CONCAT(YEAR({c}), '-Q', QUARTER({c}))",
    "year": "DATE_FORMAT({c}, '%%Y')",
}

_TYPES = {
    FIELD_TYPE.DECIMAL: "decimal",
    FIELD_TYPE.NEWDECIMAL: "decimal",
    FIELD_TYPE.TINY: "int",
    FIELD_TYPE.SHORT: "int",
    FIELD_TYPE.INT24: "int",
    FIELD_TYPE.LONG: "int",
    FIELD_TYPE.LONGLONG: "bigint",
    FIELD_TYPE.FLOAT: "float",
    FIELD_TYPE.DOUBLE: "double",
    FIELD_TYPE.DATE: "date",
    FIELD_TYPE.NEWDATE: "date",
    FIELD_TYPE.DATETIME: "datetime",
    FIELD_TYPE.TIMESTAMP: "datetime",
}

_UNKNOWN_COLUMN = re.compile(r"Unknown column '([^']+)'", re.IGNORECASE)


class MySqlWriter(SqlWriter):
    buckets: ClassVar[dict[str, str]] = BUCKETS

    def quote(self, name: str) -> str:
        return "`" + name.replace("`", "``").replace("%", "%%") + "`"

    def param(self, value: Any) -> str:
        self.params.append(value)
        return "%s"

    def time_bucket(self, col: str, grain: str) -> str:
        return self.buckets[grain].format(c=col)

    def to_float(self, expr: str) -> str:
        return f"CAST({expr} AS DOUBLE)"

    def date_param(self, value: Any) -> str:
        return f"CAST({self.param(value)} AS DATE)"

    def in_values(self, col: str, values: Sequence[Any]) -> str:
        return f"{col} IN ({', '.join(self.param(v) for v in values)})"


Translate = Callable[[BaseException], DbError]


class _Session:
    def __init__(self, conn: aiomysql.Connection, translate: Translate) -> None:
        self.conn = conn
        self._translate = translate

    async def fetch(self, sql: str, params: Sequence[Any]) -> Rows:
        try:
            async with self.conn.cursor() as cur:
                await cur.execute(sql, tuple(params))
                records = await cur.fetchall()
                given = cur.description or ()
        except Exception as exc:
            raise self._translate(exc) from exc
        return Rows(
            [d[0] for d in given],
            [tuple(r) for r in records or ()],
            [_TYPES.get(d[1], "text") for d in given],
        )


class _Pool:
    def __init__(self, pool: aiomysql.Pool, translate: Translate) -> None:
        self._pool = pool
        self._translate = translate

    @asynccontextmanager
    async def acquire(self) -> AsyncIterator[_Session]:
        try:
            conn = await self._pool.acquire()
        except Exception as exc:
            raise self._translate(exc) from exc
        try:
            yield _Session(conn, self._translate)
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


class MySqlProtocolDialect(Dialect):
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
                raise self.translate(exc) from exc
            try:
                yield _Session(conn, self.translate)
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
            raise self.translate(exc) from exc
        return _Pool(pool, self.translate)

    async def run(self, session: Any, sql: str, params: Sequence[Any], *, timeout_s: int) -> Rows:
        await session.fetch(f"SET query_timeout = {int(timeout_s)}", ())
        return await session.fetch(sql, params)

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

    async def grants(self, session: Any) -> list[str]:
        try:
            rows = await session.fetch("SHOW GRANTS", ())
        except DbError:
            return []
        return [" ".join(str(v) for v in row if v is not None).upper() for row in rows.rows]

    def writer(self) -> SqlWriter:
        return MySqlWriter()

    def embedded(self, sql: str) -> str:
        return sql.replace("%", "%%")

    def translate(self, exc: BaseException) -> DbError:
        if isinstance(exc, DbError):
            return exc
        code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else None
        msg = str(exc.args[1]) if len(exc.args) > 1 else str(exc) or exc.__class__.__name__
        if code in (1044, 1045):
            return DbError(DbErrorKind.AUTH_FAILED, t("db.badLogin"))
        if code == 1049:
            return DbError(DbErrorKind.NO_DATABASE, t("db.noDatabase", msg=msg))
        m = _UNKNOWN_COLUMN.search(msg)
        if code == 1054 or m:
            col = m.group(1).split(".")[-1] if m else None
            return DbError(DbErrorKind.MISSING_COLUMN, t("db.noColumn", msg=msg), column=col)
        if code == 1146 or re.search(r"Unknown table|does not exist", msg, re.IGNORECASE):
            return DbError(DbErrorKind.MISSING_TABLE, t("db.noTable", msg=msg))
        if "timeout" in msg.lower() and code not in (2003, 2005, 2013):
            return DbError(DbErrorKind.TIMEOUT, t("db.killed"))
        if code in (2003, 2005, 2006, 2013) or isinstance(
            exc, OSError | TimeoutError | asyncio.TimeoutError
        ):
            return DbError(DbErrorKind.UNREACHABLE, t("db.connectFailed", msg=msg))
        if isinstance(exc, pymysql.err.MySQLError):
            return DbError(DbErrorKind.FAILED, t("db.queryFailed", msg=msg))
        return DbError(DbErrorKind.UNREACHABLE, t("db.connectFailed", msg=msg))
