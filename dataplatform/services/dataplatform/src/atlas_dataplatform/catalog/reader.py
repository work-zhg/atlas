"""SourceReader：用只读账号连业务库，读导出清单、看视图现在有哪些列、数某一天有多少行。

★ 只看得到 export 这个 schema，别的表数据库直接拒绝。有备库连备库。
★ 每次用完就断：一天只用几次，不占业务库的连接。
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import asyncpg
from atlas_dataexport import MANIFEST, SCHEMA, TENANT_COLUMN, OnMissing, ReadMode, split_comment

from .model import Column
from .policy import warehouse_type

__all__ = ["ExportManifest", "SourceError", "SourceReader", "SourceSpec"]

CONNECT_TIMEOUT_S = 10
#: 数行要扫那一天的索引，再慢也不该超过它；不是任务的时长上限
COUNT_TIMEOUT_S = 600


@dataclass(frozen=True)
class SourceSpec:
    """怎么连一个业务库。密码只在内存里。"""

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
    """导出清单里的一行，和视图现在的列。"""

    view: str
    title: str
    description: str
    primary_key: tuple[str, ...]
    read_mode: ReadMode
    time_column: str | None
    on_missing: OnMissing
    columns: tuple[Column, ...]
    #: 分析库放不下的列：(列, 类型)
    unsupported: tuple[tuple[str, str], ...] = ()


class SourceError(Exception):
    """retryable：连不上、超时，过一会儿可能就好；否则是账号不对、视图没了，重试也没用。"""

    def __init__(self, message: str, *, retryable: bool, auth: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable
        self.auth = auth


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
        raise SourceError(f"{source.code} 的只读账号登录不了", retryable=False, auth=True) from exc
    except asyncpg.InvalidCatalogNameError as exc:
        raise SourceError(f"{source.code}：库 {source.database} 不存在", retryable=False) from exc
    except (OSError, TimeoutError, asyncpg.PostgresError) as exc:
        raise SourceError(f"{source.code} 连不上：{exc}", retryable=True) from exc
    try:
        yield conn
    except asyncpg.InsufficientPrivilegeError as exc:
        raise SourceError(f"{source.code}：{exc}", retryable=False, auth=True) from exc
    except (asyncpg.UndefinedTableError, asyncpg.UndefinedColumnError) as exc:
        raise SourceError(f"{source.code}：{exc}", retryable=False) from exc
    except (OSError, TimeoutError, asyncpg.PostgresError, asyncpg.InterfaceError) as exc:
        raise SourceError(f"{source.code} 读的时候出错：{exc}", retryable=True) from exc
    finally:
        await conn.close(timeout=5)


def scope(time_column: str | None, start: datetime, end: datetime, closed: Sequence[UUID]) -> str:
    """这一天的行的条件。数行和同步 Pod 用同一份，两边才对得上。

    按天追加的取 [start, end)；快照取整张。已经关闭的企业两边都不算。
    """
    parts = []
    if time_column is not None:
        col = quote(time_column)
        parts.append(f"{col} >= '{start.isoformat()}' AND {col} < '{end.isoformat()}'")
    if closed:
        gone = ", ".join(f"'{t}'" for t in closed)
        # 没有企业编号的行要留着，好在发布前查出来；NOT IN 会把它们悄悄滤掉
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
