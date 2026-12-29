from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_base import Text as Phrase
from atlas_base import uuid7
from atlas_servicekit import SpokenText, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import CheckConstraint, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from ..i18n import t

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
    PROMETHEUS = "prometheus"

    @property
    def sql(self) -> bool:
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
    OWN = "own"
    PROVIDED = "provided"


class SslMode(StrEnum):
    DISABLE = "disable"
    REQUIRE = "require"


class ConnStatus(StrEnum):
    OK = "ok"
    UNREACHABLE = "unreachable"
    AUTH_FAILED = "auth_failed"
    REVOKED = "revoked"


@dataclass(frozen=True)
class ConnectionSpec:
    kind: DbKind
    host: str
    port: int
    database: str
    schema: str | None
    ssl_mode: SslMode
    account: str


@dataclass(frozen=True)
class QueryLimits:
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
        Index("uk_rp_connection_name", "tenant_uuid", "source", "name", unique=True),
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
    name_text: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    description_text: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    shown = SpokenText("name", "name_text")
    about = SpokenText("description", "description_text")
    source: Mapped[str] = mapped_column(
        String(16), nullable=False, default=ConnSource.OWN.value, server_default="own"
    )
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    host: Mapped[str] = mapped_column(Text, nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    database_name: Mapped[str] = mapped_column(Text, nullable=False)
    schema_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    ssl_mode: Mapped[str] = mapped_column(Text, nullable=False, default=SslMode.DISABLE.value)
    account: Mapped[str] = mapped_column(Text, nullable=False)
    password_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    timeout_s: Mapped[int] = mapped_column(Integer, nullable=False)
    max_concurrent: Mapped[int] = mapped_column(Integer, nullable=False)
    server_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    writable: Mapped[bool | None] = mapped_column(nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default=ConnStatus.OK.value)
    status_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_reason_text: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    problem = SpokenText("status_reason", "status_reason_text", most=500)
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[str] = mapped_column(Text, nullable=False)

    __mapper_args__ = {"version_id_col": row_version}  # noqa: RUF012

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
        self.shown = name if isinstance(name, Phrase) else name.strip()
        self.about = description if isinstance(description, Phrase) else _filled(description)
        self.kind, self.host, self.port = spec.kind.value, spec.host, spec.port
        self.database_name, self.schema_name = spec.database, spec.schema
        self.ssl_mode, self.account = spec.ssl_mode.value, spec.account

    def needs_retest(self, spec: ConnectionSpec) -> bool:
        return spec != self.spec()

    def revoke(self) -> None:
        self.password_kms = None
        self.status, self.problem = ConnStatus.REVOKED.value, t("source.stopped")


def _filled(text: str | None) -> str | None:
    return (text or "").strip() or None
