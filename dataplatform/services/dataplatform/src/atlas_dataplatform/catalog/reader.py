from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import asyncpg
from atlas_dataexport import MANIFEST, SCHEMA, TENANT_COLUMN, OnMissing, ReadMode, split_comment

from ..errors import link_reason
from ..i18n import t
from .model import Column
from .policy import warehouse_type

__all__ = ["ExportManifest", "SourceError", "SourceMark", "SourceReader", "SourceSpec"]

CONNECT_TIMEOUT_S = 10
COUNT_TIMEOUT_S = 600


@dataclass(frozen=True)
class SourceSpec:
    code: str
    host: str
    port: int
    database: str
    account: str
    password: str

    def __repr__(self) -> str:
        return f"SourceSpec({self.code}, {self.account}@{self.host}:{self.port}/{self.database})"


@dataclass(frozen=True)
class ExportManifest:
    view: str
    title: str
    description: str
    primary_key: tuple[str, ...]
    read_mode: ReadMode
    time_column: str | None
    on_missing: OnMissing
    columns: tuple[Column, ...]
    unsupported: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class SourceMark:
    rows: int
    digest: str | None = None

    def __str__(self) -> str:
        return f"{self.rows}" if self.digest is None else f"{self.rows}:{self.digest}"


class SourceError(Exception):
    def __init__(self, message: str, *, retryable: bool, auth: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable
        self.auth = auth


def _reason(exc: Exception) -> str:
    if isinstance(exc, asyncpg.TooManyConnectionsError):
        return t("database.full")
    if isinstance(exc, asyncpg.OperatorInterventionError):
        return t("database.restarting")
    if isinstance(exc, asyncpg.PostgresConnectionError | asyncpg.InterfaceError):
        return t("link.lost")
    if isinstance(exc, asyncpg.PostgresError):
        return t("database.errorCode", sqlstate=exc.sqlstate)
    return link_reason(exc)


def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


@asynccontextmanager
async def _connect(source: SourceSpec) -> AsyncIterator[asyncpg.Connection]:
    try:
        conn = await asyncpg.connect(
            host=source.host,
            port=source.port,
            database=source.database,
            user=source.account,
            password=source.password,
            timeout=CONNECT_TIMEOUT_S,
            server_settings={"default_transaction_read_only": "on"},
        )
    except (asyncpg.InvalidPasswordError, asyncpg.InvalidAuthorizationSpecificationError) as exc:
        raise SourceError(
            t("source.loginFailed", source=source.code), retryable=False, auth=True
        ) from exc
    except asyncpg.InvalidCatalogNameError as exc:
        raise SourceError(
            t("source.noDatabase", source=source.code, database=source.database), retryable=False
        ) from exc
    except (OSError, TimeoutError, asyncpg.PostgresError) as exc:
        raise SourceError(
            t("source.connectFailed", source=source.code, reason=_reason(exc)), retryable=True
        ) from exc
    try:
        yield conn
    except asyncpg.InsufficientPrivilegeError as exc:
        raise SourceError(
            t("source.noReadPermission", source=source.code, exc=exc), retryable=False, auth=True
        ) from exc
    except (asyncpg.UndefinedTableError, asyncpg.UndefinedColumnError) as exc:
        raise SourceError(
            t("source.noObject", source=source.code, exc=exc), retryable=False
        ) from exc
    except (OSError, TimeoutError, asyncpg.PostgresError, asyncpg.InterfaceError) as exc:
        raise SourceError(
            t("source.readFailed", source=source.code, reason=_reason(exc)), retryable=True
        ) from exc
    finally:
        await conn.close(timeout=5)


def scope(time_column: str | None, start: datetime, end: datetime, closed: Sequence[UUID]) -> str:
    parts = []
    if time_column is not None:
        col = quote(time_column)
        parts.append(f"{col} >= '{start.isoformat()}' AND {col} < '{end.isoformat()}'")
    if closed:
        gone = ", ".join(f"'{t}'" for t in closed)
        parts.append(f"({TENANT_COLUMN} IS NULL OR {TENANT_COLUMN} NOT IN ({gone}))")
    return " AND ".join(parts) or "TRUE"


class SourceReader:
    async def manifest(self, source: SourceSpec) -> list[ExportManifest]:
        async with _connect(source) as conn:
            rows = await conn.fetch(f"SELECT * FROM {SCHEMA}.{MANIFEST} ORDER BY view_name")
            columns = await conn.fetch(
                "SELECT c.relname AS view, a.attname AS name, "
                "format_type(a.atttypid, a.atttypmod) AS type, "
                "COALESCE(col_description(c.oid, a.attnum), '') AS comment "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 "
                "AND NOT a.attisdropped WHERE n.nspname = $1 ORDER BY c.relname, a.attnum",
                SCHEMA,
            )
        by_view: dict[str, list[Column]] = {}
        unsupported: dict[str, list[tuple[str, str]]] = {}
        for c in columns:
            kind = warehouse_type(c["type"])
            if kind is None:
                unsupported.setdefault(c["view"], []).append((c["name"], c["type"]))
                continue
            title, unit = split_comment(c["comment"])
            by_view.setdefault(c["view"], []).append(Column(c["name"], kind, title, unit))
        return [
            ExportManifest(
                view=r["view_name"],
                title=r["title"],
                description=r["description"],
                primary_key=tuple(r["primary_key"].split(",")),
                read_mode=ReadMode(r["read_mode"]),
                time_column=r["time_column"],
                on_missing=OnMissing(r["on_missing"]),
                columns=tuple(by_view.get(r["view_name"], ())),
                unsupported=tuple(unsupported.get(r["view_name"], ())),
            )
            for r in rows
        ]

    async def count(
        self,
        source: SourceSpec,
        view: str,
        *,
        time_column: str | None,
        start: datetime,
        end: datetime,
        closed: Sequence[UUID] = (),
    ) -> int:
        where = scope(time_column, start, end, closed)
        async with _connect(source) as conn, asyncio.timeout(COUNT_TIMEOUT_S):
            value = await conn.fetchval(
                f"SELECT COUNT(*) FROM {SCHEMA}.{quote(view)} WHERE {where}",
                timeout=COUNT_TIMEOUT_S,
            )
        return int(value)

    async def mark(
        self,
        source: SourceSpec,
        view: str,
        *,
        time_column: str | None,
        start: datetime,
        end: datetime,
        closed: Sequence[UUID] = (),
    ) -> SourceMark:
        if time_column is not None:
            return SourceMark(
                await self.count(
                    source, view, time_column=time_column, start=start, end=end, closed=closed
                )
            )
        where = scope(None, start, end, closed)
        async with _connect(source) as conn, asyncio.timeout(COUNT_TIMEOUT_S):
            row = await conn.fetchrow(
                "SELECT COUNT(*) AS total, "
                "COALESCE(SUM(hashtextextended(v::text, 0)::numeric), 0)::text AS digest "
                f"FROM {SCHEMA}.{quote(view)} AS v WHERE {where}",
                timeout=COUNT_TIMEOUT_S,
            )
        assert row is not None
        return SourceMark(int(row["total"]), row["digest"])
