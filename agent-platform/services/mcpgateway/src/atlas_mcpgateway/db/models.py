from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, ClassVar, Literal
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_servicekit import (
    JSONType,
    JSONTypeNullable,
    SpokenJSON,
    SpokenText,
    UTCDateTime,
    UUIDType,
)
from atlas_tenancy import TenantOwned
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.schema import SchemaItem

from ..errors import Conflict
from ..i18n import t
from ..keys.owner import KeyOwner
from ..keys.secret import KeySecret
from ..upstream.credentials import UpstreamCredential
from ..upstream.kinds import Effect
from ..upstream.problems import ConnectProblem
from ..upstream.spec import ToolBinding, UpstreamSpec

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "pk": "pk_%(table_name)s",
}

type Visibility = Literal["public", "private"]
type ServiceStatus = Literal["draft", "enabled", "disabled"]
type ToolStatus = Literal["active", "disabled"]
type ToolNews = Literal["added", "changed", "stopped", "removed"]
type KeyType = Literal["user", "client"]
DATA_SERVER = "McpServer"
DATA_TOOL = "McpTool"
ALL_TOOLS = "*"


class KeyStatus(StrEnum):
    """停用后网关拒绝这把 Key 的所有调用，授权保留，启用后恢复。"""

    ACTIVE = "active"
    BLOCKED = "blocked"


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class _Row:
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class _ServiceColumns:
    platform: ClassVar[bool] = False

    name: Mapped[str] = mapped_column(String(24), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    visibility: Mapped[Visibility] = mapped_column(String(8), default="private", nullable=False)
    connection: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    credential: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    credential_secret_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    credential_tail: Mapped[str] = mapped_column(String(8), default="", nullable=False)
    credential_secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    descriptor: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    pass_identity: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[ServiceStatus] = mapped_column(String(16), default="enabled", nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    fetched_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    fetch_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    fetch_error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    fetch_problem = SpokenText("fetch_error", "fetch_error_text")
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    refresh_claimed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    failing_since: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    failure_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    failure_kind: Mapped[ConnectProblem | None] = mapped_column(String(24), nullable=True)

    @property
    def drafting(self) -> bool:
        return self.status == "draft"

    def upstream_spec(self, *, file: bytes | None = None, again: bool = False) -> UpstreamSpec:
        by_reflection = self.connection.get("discovery") == "reflection"
        known = None if again and by_reflection else self.descriptor
        return UpstreamSpec(
            kind=self.kind,
            connection=dict(self.connection or {}),
            credential=UpstreamCredential.of(
                self.credential,
                None if self.credential_secret_kms else self.credential_secret,
                sealed=self.credential_secret_kms,
            ),
            descriptor=known if file is None else file,
            platform=self.platform,
        )


def _service_rules(*unique: str) -> tuple[SchemaItem, ...]:
    return (
        UniqueConstraint(*unique),
        CheckConstraint("kind IN ('mcp','rest','grpc')", name="kind"),
        CheckConstraint("visibility IN ('public','private')", name="visibility"),
        CheckConstraint("status IN ('draft','enabled','disabled')", name="status"),
    )


class McpService(TenantOwned, _ServiceColumns, _Row, Base):
    __tablename__ = "mcp_service"
    __table_args__ = _service_rules("tenant_uuid", "name")

    draft_scope: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)


class McpPlatformService(_ServiceColumns, _Row, Base):
    __tablename__ = "mcp_platform_service"
    platform: ClassVar[bool] = True
    __table_args__ = _service_rules("name")


class _ToolColumns:
    service_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    input_schema: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    annotations: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    effect: Mapped[Effect] = mapped_column(String(16), default="write", nullable=False)
    mapping: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    status: Mapped[ToolStatus] = mapped_column(String(16), default="active", nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    issues: Mapped[list[str]] = mapped_column(SpokenJSON, default=list, nullable=False)
    previous: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    removed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    scene: Mapped[str] = mapped_column(Text, default="", server_default="", nullable=False)
    news: Mapped[ToolNews | None] = mapped_column(String(16), nullable=True)

    def callable(self) -> bool:
        return self.status == "active" and self.removed_at is None and not self.issues

    def told(self) -> str:
        return f"{self.scene}\n{self.description}".strip() if self.scene else self.description

    def told_annotations(self) -> dict[str, Any] | None:
        if self.effect != "destructive":
            return self.annotations
        return {**(self.annotations or {}), "readOnlyHint": False, "destructiveHint": True}

    def binding(self) -> ToolBinding:
        return ToolBinding(self.name, dict(self.mapping or {}))


def _tool_rules() -> tuple[SchemaItem, ...]:
    return (
        UniqueConstraint("service_uuid", "name"),
        CheckConstraint("effect IN ('read','write','destructive')", name="effect"),
        CheckConstraint("status IN ('active','disabled')", name="status"),
    )


class McpTool(TenantOwned, _ToolColumns, _Row, Base):
    __tablename__ = "mcp_tool"
    __table_args__ = _tool_rules()


class McpPlatformTool(_ToolColumns, _Row, Base):
    __tablename__ = "mcp_platform_tool"
    __table_args__ = _tool_rules()


AnyService = McpService | McpPlatformService
AnyTool = McpTool | McpPlatformTool


class ApiKey(TenantOwned, _Row, Base):
    __tablename__ = "mcp_api_key"

    key_type: Mapped[KeyType] = mapped_column(String(16), nullable=False)
    user_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    client_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    client_code: Mapped[str | None] = mapped_column(String(128), nullable=True)
    name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    client_uid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    moved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    subject_uid: Mapped[UUID | None] = mapped_column(UUIDType, unique=True, nullable=True)
    secret_digest: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    secret_tail: Mapped[str] = mapped_column(String(8), default="", nullable=False)
    secret_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    secret: Mapped[str | None] = mapped_column(String(80), unique=True, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    rotated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    @classmethod
    def of(cls, owner: KeyOwner, name: str) -> ApiKey:
        return cls(
            uuid=uuid7(),
            key_type=owner.key_type,
            user_uuid=owner.user_uuid,
            client_type=owner.client_type,
            client_code=owner.client_code,
            name=name[:200],
            moved=True,
        )

    @property
    def issued(self) -> bool:
        return self.secret_digest is not None

    @property
    def holder(self) -> UUID | None:
        return self.user_uuid if self.key_type == "user" else self.client_uid

    def bind(self, holder: UUID) -> None:
        if self.holder is None:
            self.client_uid = holder
        elif self.holder != holder:
            raise Conflict(t("key.boundToOther"))

    @property
    def owner(self) -> KeyOwner:
        return KeyOwner(self.key_type, self.user_uuid, self.client_type, self.client_code)

    @property
    def target(self) -> str:
        return self.owner.target()

    def rotate(self) -> str:
        secret = KeySecret.generate()
        self.secret_digest, self.secret_tail = secret.digest, secret.tail
        self.secret = self.secret_kms = None
        self.rotated_at = utcnow()
        return secret.text

    def block(self) -> None:
        self.status = KeyStatus.BLOCKED.value

    def unblock(self) -> None:
        self.status = KeyStatus.ACTIVE.value

    __table_args__ = (
        CheckConstraint("key_type IN ('user','client')", name="key_type"),
        CheckConstraint("status IN ('active','blocked')", name="status"),
        CheckConstraint(
            "(key_type = 'user') = (user_uuid IS NOT NULL)"
            " AND (key_type = 'client') = (client_type IS NOT NULL AND client_code IS NOT NULL)",
            name="owner",
        ),
        Index(
            "uq_mcp_api_key_user",
            "user_uuid",
            unique=True,
            postgresql_where=text("key_type = 'user'"),
        ),
        Index(
            "uq_mcp_api_key_client",
            "client_type",
            "client_code",
            unique=True,
            postgresql_where=text("key_type = 'client'"),
        ),
    )


class McpKeyScope(TenantOwned, _Row, Base):
    __tablename__ = "mcp_key_scope"

    key_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    service_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    tool_name: Mapped[str] = mapped_column(String(128), nullable=False)

    __table_args__ = (UniqueConstraint("key_uuid", "service_uuid", "tool_name"),)


class McpDataObject(TenantOwned, _Row, Base):
    __tablename__ = "mcp_data_object"

    data_code: Mapped[str] = mapped_column(String(16), nullable=False)
    data_id: Mapped[str] = mapped_column(String(160), nullable=False)
    service_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "data_code", "data_id"),
        CheckConstraint("data_code IN ('McpServer','McpTool')", name="data_code"),
    )


class McpAudit(TenantOwned, _Row, Base):
    __tablename__ = "mcp_audit"

    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target: Mapped[str] = mapped_column(String(200), nullable=False)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)

    __table_args__ = (Index("ix_mcp_audit_target_at", "target", "created_at"),)
