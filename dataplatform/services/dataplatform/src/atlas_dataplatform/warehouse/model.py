"""分析库里的东西怎么描述。只有值对象，不发语句。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum

__all__ = [
    "ColumnSpec",
    "LoadState",
    "LoadStatus",
    "ReaderLimits",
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
    """★ 标识符都由程序生成，这里再核一遍才拼进语句：不合规就是代码问题，直接报错。"""
    if not _IDENT.match(name):
        raise ValueError(f"不合规的标识符：{name!r}")
    return name


class WarehouseRole(StrEnum):
    """平台自己的三个账号，各有各的权限。"""

    #: 管原始库；同步 Pod 里也是它
    SYNC = "sync"
    #: 读原始库，管加工库
    TRANSFORM = "transform"
    #: 建企业的库、视图、账号；只在开通、关闭企业和对资源组时用
    ADMIN = "admin"


class Zone(StrEnum):
    """平台自己的两个库。值就是 StarRocks 里的库名。"""

    #: 平台原始库：从导出视图读来的原样数据
    RAW = "ods"
    #: 平台加工库：维度、明细、汇总
    MODELED = "dw"

    @property
    def owner(self) -> WarehouseRole:
        return WarehouseRole.SYNC if self is Zone.RAW else WarehouseRole.TRANSFORM


class Span(StrEnum):
    """一次换上去换多大一块。"""

    #: 一天一块：重跑哪天只动哪天
    DAILY = "daily"
    #: 整表一块：如「见过的会话」，每天在上一版上累加，整张一起换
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
    #: 分块的那一列（DATE）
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
        """这一块的起止（左闭右开）。"""
        if self.span is Span.WHOLE:
            return date(1, 1, 1), date(9999, 12, 31)
        return biz_date, biz_date + timedelta(days=1)


@dataclass(frozen=True)
class Staging:
    """一次尝试专用的临时块。名字带运行编号和尝试号，两次尝试不会同名。"""

    table: TableSpec
    biz_date: date
    name: str

    @property
    def slice(self) -> Slice:
        return Slice(self.table, self.biz_date, self.name)


@dataclass(frozen=True)
class Slice:
    """一张表的一块：正式的那一天，或者某个临时块。"""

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
    """企业发布库里的一张视图。"""

    name: str
    comment: str
    columns: tuple[ColumnSpec, ...]
    select: str


@dataclass(frozen=True)
class ReaderLimits:
    max_connections: int


class LoadState(StrEnum):
    #: 分析库里没有这个标签：没发出去，或者太久了已经清掉
    UNKNOWN = "unknown"
    RUNNING = "running"
    FINISHED = "finished"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class LoadStatus:
    state: LoadState
    rows: int = 0
    #: 已经扫描的行数：看有没有进展
    scanned: int = 0
    error: str = ""


class WarehouseErrorKind(StrEnum):
    UNREACHABLE = "unreachable"
    AUTH = "auth"
    #: 语句本身的问题：重试也一样
    REJECTED = "rejected"


@dataclass
class WarehouseError(Exception):
    kind: WarehouseErrorKind
    message: str
    code: int | None = field(default=None)

    def __str__(self) -> str:
        return self.message
