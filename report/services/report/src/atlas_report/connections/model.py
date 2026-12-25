"""Connection：一个分析库连接（c4-model/report/code-connections.html 的 Connection、QueryLimits；
表 rp_connection）。两种来历：企业自己添加的；平台提供的（数据平台开通企业时登记）。

★ 两种都属于一个企业（TenantOwned），按企业自动过滤：企业 A 的请求里查不到 B 的连接。
★ 密码只以 KMS 密文存（password_kms），界面、接口、日志都不回显，只在建新连接时解密。
★ 地址、库、账号、密码任何一项变了都要重新测试才能保存；保存时版本号 + 1，旧连接池随之作废。
★ 平台提供的：企业看不到地址和账号，改不了、删不掉；撤销只清密码、标成已撤销，行留着 —— 上面
  可能还建着数据集。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import CheckConstraint, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

if TYPE_CHECKING:
    from ..params import Params

__all__ = [
    "DEFAULT_PORT",
    "KIND_TEXT",
    "ConnSource",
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
    STARROCKS = "starrocks"
    #: 指标库：没有库和表，用 PromQL 查；能不带账号
    PROMETHEUS = "prometheus"

    @property
    def sql(self) -> bool:
        """有库、有表、用 SQL 查的。"""
        return self is not DbKind.PROMETHEUS


KIND_TEXT = {
    DbKind.POSTGRESQL: "PostgreSQL",
    DbKind.DORIS: "Apache Doris",
    DbKind.STARROCKS: "StarRocks",
    DbKind.PROMETHEUS: "Prometheus",
}
DEFAULT_PORT = {
    DbKind.POSTGRESQL: 5432,
    DbKind.DORIS: 9030,
    DbKind.STARROCKS: 9030,
    DbKind.PROMETHEUS: 9090,
}


class ConnSource(StrEnum):
    #: 企业自己添加
    OWN = "own"
    #: 平台提供
    PROVIDED = "provided"


class SslMode(StrEnum):
    DISABLE = "disable"
    #: 加密但不校验证书：按检查过的 IP 直连，没法校验主机名
    REQUIRE = "require"


class ConnStatus(StrEnum):
    OK = "ok"
    UNREACHABLE = "unreachable"
    AUTH_FAILED = "auth_failed"
    #: 平台撤销了（只有平台提供的会这样）
    REVOKED = "revoked"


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


class Connection(TenantOwned, Timestamps, Base):
    __tablename__ = "rp_connection"
    __table_args__ = (
        # 同一种来历里名字不重复：平台登记时不会和企业自己起的名字撞上
        Index("uk_rp_connection_name", "tenant_uuid", "source", "name", unique=True),
        # 一个企业、一个提供方只有一条，重复登记是覆盖；企业自己的 provider 为空，不受限
        Index("uk_rp_connection_provider", "tenant_uuid", "provider", unique=True),
        CheckConstraint(
            "kind IN ('postgresql','doris','starrocks','prometheus')", name="kind_enum"
        ),
        CheckConstraint(
            "status IN ('ok','unreachable','auth_failed','revoked')", name="status_enum"
        ),
        CheckConstraint(
            "(source = 'own' AND provider IS NULL)"
            " OR (source = 'provided' AND provider IS NOT NULL)",
            name="source_enum",
        ),
        CheckConstraint(
            "password_kms IS NOT NULL OR status = 'revoked' OR kind = 'prometheus'",
            name="password",
        ),
    )

    id: Mapped[int] = pk()
    conn_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(
        String(16), nullable=False, default=ConnSource.OWN.value, server_default="own"
    )
    #: 平台提供的才有：谁登记的，如 dataplatform
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    host: Mapped[str] = mapped_column(Text, nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    #: 指标库没有库、可以没有账号：存空串
    database_name: Mapped[str] = mapped_column(Text, nullable=False)
    #: PostgreSQL：只列这个 Schema 的表；Doris、StarRocks 没有
    schema_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    ssl_mode: Mapped[str] = mapped_column(Text, nullable=False, default=SslMode.DISABLE.value)
    account: Mapped[str] = mapped_column(Text, nullable=False)
    #: KMS 密文；不回显。撤销后清空；不用登录的指标库也是空的
    password_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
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

    __mapper_args__ = {"version_id_col": row_version}  # noqa: RUF012 —— SQLAlchemy 规定的名字

    @property
    def provided(self) -> bool:
        return self.source == ConnSource.PROVIDED

    @property
    def revoked(self) -> bool:
        return self.status == ConnStatus.REVOKED

    @property
    def sql(self) -> bool:
        return DbKind(self.kind).sql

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

    def revise(self, *, name: str, description: str | None, spec: ConnectionSpec) -> None:
        """改名称、地址、账号。密码另外换。"""
        self.name = name.strip()
        self.description = (description or "").strip() or None
        self.kind, self.host, self.port = spec.kind.value, spec.host, spec.port
        self.database_name, self.schema_name = spec.database, spec.schema
        self.ssl_mode, self.account = spec.ssl_mode.value, spec.account

    def needs_retest(self, spec: ConnectionSpec) -> bool:
        """连到哪、用哪个账号变了，要重新测过才能存。"""
        return spec != self.spec()

    def revoke(self) -> None:
        """平台撤销：清掉密码，立刻取不到数。"""
        self.password_kms = None
        self.status, self.status_reason = ConnStatus.REVOKED.value, "平台停用了这个分析库"
