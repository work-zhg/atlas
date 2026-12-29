from __future__ import annotations

import asyncio
import time
from collections.abc import Collection, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol

import aiomysql
import pymysql
import sqlglot
from atlas_base import utcnow
from sqlglot import exp
from sqlglot.errors import SqlglotError

from ..errors import Conflict, Invalid, Unavailable
from ..i18n import t
from ..settings import MonitoringSettings
from .model import Cell, QueryResult, ResultColumn

__all__ = ["AnalyticsDb", "StarRocksDb", "check_sql", "to_result"]

CONNECT_TIMEOUT_S = 5
GRACE_S = 3
_UNREACHABLE = frozenset({1044, 1045, 2003, 2005, 2006, 2013, 2014, 2055, 5203})

_EXACT = 2**53


class AnalyticsDb(Protocol):
    async def run(self, sql: str) -> QueryResult: ...


def check_sql(sql: str, schemas: Collection[str]) -> list[str]:
    try:
        trees = [t for t in sqlglot.parse(sql, read="starrocks") if t is not None]
    except SqlglotError as exc:
        first = str(exc).splitlines()[0]
        raise Invalid("SQL_NOT_ALLOWED", t("sql.syntax", first=first)) from exc
    if len(trees) != 1 or not isinstance(trees[0], exp.Query):
        raise Invalid("SQL_NOT_ALLOWED", t("sql.onlySelect"))
    tree = trees[0]
    if tree.find(exp.Into):
        raise Invalid("SQL_NOT_ALLOWED", t("sql.noInto"))
    ctes = {c.alias_or_name for c in tree.find_all(exp.CTE)}
    tables: set[str] = set()
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise Invalid("SQL_NOT_ALLOWED", t("sql.notAllowed", sql=table.sql("starrocks")))
        if not table.db and table.name in ctes:
            continue
        if table.catalog or table.db not in schemas:
            allowed = "、".join(sorted(schemas))
            raise Invalid(
                "SQL_NOT_ALLOWED",
                t("sql.tableForm", sql=table.sql("starrocks"), allowed=allowed),
            )
        tables.add(f"{table.db}.{table.name}")
    if not tables:
        raise Invalid("SQL_NOT_ALLOWED", t("sql.noTable"))
    return sorted(tables)


def to_result(
    names: Sequence[str], rows: Sequence[Sequence[Any]], elapsed_ms: int, data_at: datetime | None
) -> QueryResult:
    if len(set(names)) != len(names):
        raise Invalid("RESULT_SHAPE", t("sql.duplicateColumn"))
    cells = [[_cell(v) for v in row] for row in rows]
    columns = [
        ResultColumn(name, all(row[i] is None or isinstance(row[i], float) for row in cells))
        for i, name in enumerate(names)
    ]
    return QueryResult(
        columns, [dict(zip(names, row, strict=True)) for row in cells], elapsed_ms, data_at
    )


def _cell(value: Any) -> Cell:
    match value:
        case None | str():
            return value
        case int() if abs(value) > _EXACT:
            return str(value)
        case int() | float() | Decimal():
            return float(value)
        case date():
            return value.isoformat()
        case bytes():
            return value.decode(errors="replace")
    return str(value)


class StarRocksDb:
    def __init__(self, settings: MonitoringSettings) -> None:
        self._settings = settings

    async def run(self, sql: str) -> QueryResult:
        s = self._settings
        if not s.sql_open:
            raise Conflict("SQL_CLOSED", t("sql.noSource"))
        tables = check_sql(sql, s.analytics_schemas)
        try:
            async with asyncio.timeout(s.query_timeout_s + CONNECT_TIMEOUT_S + GRACE_S):
                return await self._run(sql, tables)
        except TimeoutError as exc:
            raise Invalid("ANALYTICS_REFUSED", t("sql.timeout", count=s.query_timeout_s)) from exc
        except (pymysql.err.MySQLError, OSError) as exc:
            raise _translate(exc) from exc

    async def _run(self, sql: str, tables: list[str]) -> QueryResult:
        s = self._settings
        login = s.login_pair("analytics_user", "analytics_password")
        user, password = login or ("", "")
        conn = await aiomysql.connect(
            host=s.analytics_host,
            port=s.analytics_port,
            user=user,
            password=password,
            connect_timeout=CONNECT_TIMEOUT_S,
            init_command=f"SET query_timeout = {int(s.query_timeout_s)}",
            autocommit=True,
            charset="utf8mb4",
        )
        try:
            data_at = await self._progress(conn, tables)
            started = time.perf_counter()
            async with conn.cursor(aiomysql.SSCursor) as cur:
                await cur.execute(sql)
                names = [d[0] for d in cur.description or ()]
                rows = await cur.fetchmany(s.query_max_rows + 1)
                if len(rows) > s.query_max_rows:
                    raise Invalid(
                        "RESULT_SHAPE",
                        t("sql.tooManyRows", most=f"{s.query_max_rows:,}"),
                    )
                elapsed = round((time.perf_counter() - started) * 1000)
                return to_result(names, rows, elapsed, data_at)
        finally:
            conn.close()

    async def _progress(self, conn: aiomysql.Connection, tables: list[str]) -> datetime:
        s = self._settings
        names = ", ".join(f"'{pymysql.converters.escape_string(t)}'" for t in tables)
        async with conn.cursor() as cur:
            await cur.execute(
                f"SELECT table_name, unix_timestamp(synced_at) FROM {s.analytics_progress}"
                f" WHERE table_name IN ({names})"
            )
            found = {str(n): float(at) for n, at in await cur.fetchall() if at is not None}
        if missing := [t for t in tables if t not in found]:
            raise Unavailable("ANALYTICS_STALE", t("sql.notSynced", missing=list(missing)))
        oldest = min(tables, key=lambda t: found[t])
        data_at = datetime.fromtimestamp(found[oldest], UTC)
        late = utcnow() - data_at
        if late > timedelta(seconds=s.query_max_lag_s):
            minutes = round(late.total_seconds() / 60)
            raise Unavailable("ANALYTICS_STALE", t("sql.lagging", oldest=oldest, count=minutes))
        return data_at


def _translate(exc: Exception) -> Invalid | Unavailable:
    code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else None
    message = str(exc.args[1]) if len(exc.args) > 1 else str(exc) or type(exc).__name__
    if code in _UNREACHABLE or not isinstance(exc, pymysql.err.MySQLError):
        return Unavailable("ANALYTICS_UNREACHABLE", t("sql.unreachable", message=message))
    return Invalid("ANALYTICS_REFUSED", t("sql.failed", message=message))
