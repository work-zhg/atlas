from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

from ..model import ConnectionSpec, DbKind

__all__ = [
    "GRAINS",
    "ColumnInfo",
    "DbError",
    "DbErrorKind",
    "DbSession",
    "Dialect",
    "Driver",
    "Pool",
    "Probe",
    "Rows",
    "SqlWriter",
    "TableInfo",
    "label_from_comment",
]

GRAINS = ("day", "week", "month", "quarter", "year")


@dataclass(frozen=True)
class TableInfo:
    name: str
    comment: str = ""
    rows: int | None = None


@dataclass(frozen=True)
class ColumnInfo:
    name: str
    db_type: str
    comment: str = ""


@dataclass
class Rows:
    columns: list[str]
    rows: list[tuple[Any, ...]] = field(default_factory=list)


class DbErrorKind(StrEnum):
    UNREACHABLE = "unreachable"
    AUTH_FAILED = "auth_failed"
    NO_DATABASE = "no_database"
    TIMEOUT = "timeout"
    MISSING_COLUMN = "missing_column"
    MISSING_TABLE = "missing_table"
    REVOKED = "revoked"
    BAD_QUERY = "bad_query"
    TOO_LARGE = "too_large"
    FAILED = "failed"


class DbError(Exception):
    def __init__(self, kind: DbErrorKind, message: str, *, column: str | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.column = column


class DbSession(Protocol):
    async def fetch(self, sql: str, params: Sequence[Any]) -> Rows: ...


class Pool[S](Protocol):
    def acquire(self) -> AbstractAsyncContextManager[S]: ...

    async def close(self) -> None: ...


class SqlWriter(ABC):
    def __init__(self) -> None:
        self.params: list[Any] = []

    @abstractmethod
    def quote(self, name: str) -> str: ...

    @abstractmethod
    def param(self, value: Any) -> str: ...

    @abstractmethod
    def time_bucket(self, col: str, grain: str) -> str: ...

    @abstractmethod
    def to_float(self, expr: str) -> str: ...

    @abstractmethod
    def date_param(self, value: Any) -> str: ...

    @abstractmethod
    def in_values(self, col: str, values: Sequence[Any]) -> str: ...

    @abstractmethod
    def literal_text(self, text: str) -> str: ...


@dataclass(frozen=True)
class Probe:
    version: str
    tables: int | None = None
    writable: bool | None = None


class Driver[S](ABC):
    kind: DbKind

    @abstractmethod
    async def connect(
        self, ip: str, spec: ConnectionSpec, password: str, *, timeout: float
    ) -> AbstractAsyncContextManager[S]: ...

    @abstractmethod
    async def open_pool(
        self, ip: str, spec: ConnectionSpec, password: str, *, max_size: int, timeout: float
    ) -> Pool[S]: ...

    @abstractmethod
    async def probe(self, session: S, spec: ConnectionSpec) -> Probe: ...


class Dialect(Driver[DbSession]):
    read_only_txn: bool

    async def probe(self, session: DbSession, spec: ConnectionSpec) -> Probe:
        return Probe(
            version=await self.version(session),
            tables=len(await self.tables(session, spec)),
            writable=await self.can_write(session, spec),
        )

    @abstractmethod
    async def run(
        self, session: DbSession, sql: str, params: Sequence[Any], *, timeout_s: int
    ) -> Rows: ...

    @abstractmethod
    async def version(self, session: DbSession) -> str: ...

    @abstractmethod
    async def tables(self, session: DbSession, spec: ConnectionSpec) -> list[TableInfo]: ...

    @abstractmethod
    async def columns(
        self, session: DbSession, spec: ConnectionSpec, table: str
    ) -> list[ColumnInfo]: ...

    @abstractmethod
    async def can_write(self, session: DbSession, spec: ConnectionSpec) -> bool: ...

    @abstractmethod
    def writer(self) -> SqlWriter: ...

    @abstractmethod
    def table_ref(self, spec: ConnectionSpec, table: str) -> str: ...


_COMMENT_UNIT = re.compile(r"[（(].*?[）)]")


def label_from_comment(comment: str, fallback: str) -> str:
    text = _COMMENT_UNIT.sub("", comment or "").strip()
    return text or fallback
