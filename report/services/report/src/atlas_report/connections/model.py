"""Connection：企业添加的一个分析库连接（c4-model/report/code-connections.html 的 Connection、
QueryLimits；表 rp_connection）。

★ 连接属于添加它的企业（TenantOwned），按企业自动过滤：企业 A 的请求里查不到 B 的连接。
★ 密码只以 KMS 密文存（password_kms），界面、接口、日志都不回显，只在建新连接时解密。
★ 地址、库、账号、密码任何一项变了都要重新测试才能保存；保存时版本号 + 1，旧连接池随之作废。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any, ClassVar
from uuid import UUID

from atlas_tenancy import TenantOwned
from sqlalchemy import Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from ..db.types import UTCDateTime, UUIDType, uuid7

if TYPE_CHECKING:
    from ..params import Params

__all__ = [
    "DEFAULT_PORT",
    "KIND_TEXT",
    "ConnStatus",
    "Connection",
    "ConnectionSpec",
    "DbKind",
    "QueryLimits",
    "SslMode",
]


class DbKind(StrEnum):
    POSTGRESQL = "postgresql"
    DORIS = "doris"


KIND_TEXT = {DbKind.POSTGRESQL: "PostgreSQL", DbKind.DORIS: "Apache Doris"}
DEFAULT_PORT = {DbKind.POSTGRESQL: 5432, DbKind.DORIS: 9030}


class SslMode(StrEnum):
    DISABLE = "disable"
    #: 加密但不校验证书：按检查过的 IP 直连，没法校验主机名
    REQUIRE = "require"


class ConnStatus(StrEnum):
    OK = "ok"
    UNREACHABLE = "unreachable"
    AUTH_FAILED = "auth_failed"


@dataclass(frozen=True)
class ConnectionSpec:
    """怎么连：测试连接、建连接池都只用这几样（不含密码）。"""

    kind: DbKind
    host: str
    port: int
    database: str
    schema: str | None
    ssl_mode: SslMode
    account: str


@dataclass(frozen=True)
class QueryLimits:
    """这个库的取数限制。默认取系统参数，只能比系统参数更严。"""

    timeout_s: int
    max_concurrent: int

    def clamp(self, params: Params) -> QueryLimits:
        return QueryLimits(
            timeout_s=max(1, min(self.timeout_s, params.default_timeout_s)),
            max_concurrent=max(1, min(self.max_concurrent, params.default_concurrency)),
        )


#: 改了这些要重新测试
RETEST_FIELDS = frozenset(
    {"kind", "host", "port", "database_name", "schema_name", "ssl_mode", "account"}
)


class Connection(TenantOwned, Timestamps, Base):
    __tablename__ = "rp_connection"
    __table_args__ = (Index("uk_rp_connection_name", "tenant_uuid", "name", unique=True),)

    id: Mapped[int] = pk()
    conn_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    host: Mapped[str] = mapped_column(Text, nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    database_name: Mapped[str] = mapped_column(Text, nullable=False)
    #: PostgreSQL：只列这个 Schema 的表；Doris 没有
    schema_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    ssl_mode: Mapped[str] = mapped_column(Text, nullable=False, default=SslMode.DISABLE.value)
    account: Mapped[str] = mapped_column(Text, nullable=False)
    #: KMS 密文；不回显
    password_kms: Mapped[str] = mapped_column(Text, nullable=False)
    timeout_s: Mapped[int] = mapped_column(Integer, nullable=False)
    max_concurrent: Mapped[int] = mapped_column(Integer, nullable=False)
    #: 最近一次测试看到的版本，如 PostgreSQL 16.4、Doris 3.0.6
    server_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 最近一次测试时账号能不能写（能写只提醒）
    writable: Mapped[bool | None] = mapped_column(nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default=ConnStatus.OK.value)
    status_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 乐观锁；也是连接池的版本
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[str] = mapped_column(Text, nullable=False)

    __mapper_args__: ClassVar[dict[str, Any]] = {"version_id_col": row_version}

    def spec(self) -> ConnectionSpec:
        return ConnectionSpec(
            kind=DbKind(self.kind),
            host=self.host,
            port=self.port,
            database=self.database_name,
            schema=self.schema_name,
            ssl_mode=SslMode(self.ssl_mode),
            account=self.account,
        )

    def limits(self) -> QueryLimits:
        return QueryLimits(self.timeout_s, self.max_concurrent)
