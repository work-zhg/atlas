from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum

__all__ = [
    "ColumnSpec",
    "LoadState",
    "LoadStatus",
    "ReaderAccount",
    "ReaderRole",
    "Slice",
    "Span",
    "Staging",
    "TableSpec",
    "ViewSpec",
    "WarehouseError",
    "WarehouseErrorKind",
    "WarehouseRole",
    "Zone",
    "identifier",
]

_IDENT = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def identifier(name: str) -> str:
    if not _IDENT.match(name):
        raise ValueError(f"不合规的标识符：{name!r}")
    return name


class WarehouseRole(StrEnum):
    SYNC = "sync"
    TRANSFORM = "transform"
    ADMIN = "admin"


class Zone(StrEnum):
    RAW = "ods"
    MODELED = "dw"

    @property
    def owner(self) -> WarehouseRole:
        return WarehouseRole.SYNC if self is Zone.RAW else WarehouseRole.TRANSFORM


class Span(StrEnum):
    DAILY = "daily"
    WHOLE = "whole"


@dataclass(frozen=True)
class ColumnSpec:
    name: str
    type: str
    comment: str = ""


@dataclass(frozen=True)
class TableSpec:
    zone: Zone
    name: str
    comment: str
    columns: tuple[ColumnSpec, ...]
    date_column: str
    span: Span = Span.DAILY

    @property
    def ref(self) -> str:
        return f"`{self.zone.value}`.`{identifier(self.name)}`"

    @property
    def column_names(self) -> list[str]:
        return [identifier(c.name) for c in self.columns]

    def partition(self, biz_date: date) -> str:
        return "p_all" if self.span is Span.WHOLE else f"p{biz_date:%Y%m%d}"

    def bounds(self, biz_date: date) -> tuple[date, date]:
        if self.span is Span.WHOLE:
            return date(1, 1, 1), date(9999, 12, 31)
        return biz_date, biz_date + timedelta(days=1)


@dataclass(frozen=True)
class Staging:
    table: TableSpec
    biz_date: date
    name: str

    @property
    def slice(self) -> Slice:
        return Slice(self.table, self.biz_date, self.name)


@dataclass(frozen=True)
class Slice:
    table: TableSpec
    biz_date: date
    staging: str | None = None

    @property
    def ref(self) -> str:
        if self.staging is not None:
            return f"{self.table.ref} TEMPORARY PARTITION (`{identifier(self.staging)}`)"
        return f"{self.table.ref} PARTITION (`{self.table.partition(self.biz_date)}`)"


@dataclass(frozen=True)
class ViewSpec:
    name: str
    comment: str
    columns: tuple[ColumnSpec, ...]
    select: str


class ReaderRole(StrEnum):
    REPORT = "report_reader"
    ALERT = "alert_reader"

    @property
    def account(self) -> str:
        return "view_report" if self is ReaderRole.REPORT else "view_alert"


@dataclass(frozen=True)
class ReaderAccount:
    role: ReaderRole
    password: str = field(repr=False)
    max_connections: int


class LoadState(StrEnum):
    UNKNOWN = "unknown"
    RUNNING = "running"
    FINISHED = "finished"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class LoadStatus:
    state: LoadState
    rows: int = 0
    scanned: int = 0
    error: str = ""


class WarehouseErrorKind(StrEnum):
    UNREACHABLE = "unreachable"
    AUTH = "auth"
    REJECTED = "rejected"


@dataclass
class WarehouseError(Exception):
    kind: WarehouseErrorKind
    message: str
    code: int | None = field(default=None)

    def __str__(self) -> str:
        return self.message
