"""Driver、Dialect：一类库怎么连、SQL 怎么写（c4-model/report/code-connections.html 的扩展点）。

加一种库只加一个实现：数据集、图表存的都是结构化定义，和库类型无关。

Driver   每一类库都有的：
    连接        connect（测试用，单个连接）、open_pool（取数用）；超时、SSL 都在这里
    测试        probe：版本、能读几张表、账号能不能写
Dialect  关系库在它上面再加：
    只读        run：PostgreSQL 放在只读事务里；Doris、StarRocks 没有只读事务，只发平台生成的 SELECT
    表结构      tables、columns（带库里的注释）、can_write（账号能不能写，只提醒）
    写法        SqlWriter：标识符引号、参数占位符、时间分组、转小数、IN 列表

★ 失败一律翻译成 DbError（按 kind 处理），上层不认识驱动的异常。
"""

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

#: 时间分组的粒度。日 / 周只给按日更新的数据集用
GRAINS = ("day", "week", "month", "quarter", "year")


@dataclass(frozen=True)
class TableInfo:
    name: str
    comment: str = ""
    #: 估算行数（库给不出时为空）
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
    #: 平台撤销了这个连接
    REVOKED = "revoked"
    #: PromQL 写得不对、算不出来；原话能给写它的人看
    BAD_QUERY = "bad_query"
    #: 返回的内容超过上限
    TOO_LARGE = "too_large"
    FAILED = "failed"


class DbError(Exception):
    def __init__(self, kind: DbErrorKind, message: str, *, column: str | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.column = column


class DbSession(Protocol):
    """一个连接上的只读操作。"""

    async def fetch(self, sql: str, params: Sequence[Any]) -> Rows: ...


class Pool[S](Protocol):
    def acquire(self) -> AbstractAsyncContextManager[S]: ...

    async def close(self) -> None: ...


class SqlWriter(ABC):
    """一条 SQL 的写法和它的参数。用户选的值一律走参数，不拼进语句。"""

    def __init__(self) -> None:
        self.params: list[Any] = []

    @abstractmethod
    def quote(self, name: str) -> str: ...

    @abstractmethod
    def param(self, value: Any) -> str:
        """登记一个参数，返回占位符。"""

    @abstractmethod
    def time_bucket(self, col: str, grain: str) -> str:
        """时间按粒度分组后的文本：日 2026-01-05、周 2026-01-05（周一）、月 2026-01、季 2026-Q1、
        年 2026。各方言给出同样的形状，前端只认这一种。"""

    @abstractmethod
    def to_float(self, expr: str) -> str:
        """除法前把分子转成小数：两个整数相除不能变成整除。"""

    @abstractmethod
    def date_param(self, value: Any) -> str:
        """日期参数（时间筛选的起止）。"""

    @abstractmethod
    def in_values(self, col: str, values: Sequence[Any]) -> str: ...

    @abstractmethod
    def literal_text(self, text: str) -> str:
        """语句里写死的文本常量（只给方言自己用，不收用户输入）。"""


@dataclass(frozen=True)
class Probe:
    """测试连接看到的。指标库没有表，也写不进去：后两样为空。"""

    version: str
    tables: int | None = None
    writable: bool | None = None


class Driver[S](ABC):
    """一类库怎么连。S 是连上以后能做什么：关系库是 DbSession，指标库是 PromSession。"""

    kind: DbKind

    @abstractmethod
    async def connect(
        self, ip: str, spec: ConnectionSpec, password: str, *, timeout: float
    ) -> AbstractAsyncContextManager[S]:
        """单个连接（测试连接用），用完关掉。"""

    @abstractmethod
    async def open_pool(
        self, ip: str, spec: ConnectionSpec, password: str, *, max_size: int, timeout: float
    ) -> Pool[S]: ...

    @abstractmethod
    async def probe(self, session: S, spec: ConnectionSpec) -> Probe: ...


class Dialect(Driver[DbSession]):
    #: 有没有只读事务（PostgreSQL 有；Doris、StarRocks 没有，靠只读账号 + 只发 SELECT）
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
    ) -> Rows:
        """只读执行一条查询，超时由库自己停下。"""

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
    """字段注释当显示名：去掉括号里的单位（「销售额（元）」→「销售额」）。"""
    text = _COMMENT_UNIT.sub("", comment or "").strip()
    return text or fallback
