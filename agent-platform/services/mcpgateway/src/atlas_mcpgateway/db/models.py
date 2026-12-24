"""MCP 网关的表（MCP 网关原型 agent-platform/doc/prototype/mcp-gateway.html）。

    mcp_service   服务：类型（MCP 代理 / REST 转换 / gRPC 转换）、可见性、连接、上游凭据、状态；
                  MCP 代理还有从上游拉取定义的结果
    mcp_tool      工具：定义（MCP 代理从上游拉来；REST / gRPC 由管理员定义）、映射、副作用、状态
    mcp_platform_service、mcp_platform_tool
                  平台服务和它的工具（例如知识库）：不属于任何租户，所有租户可见，只能由运维命令行
                  登记。列和 mcp_service、mcp_tool 一样（共用 _ServiceColumns、_ToolColumns）
    mcp_api_key   API Key：用户 Key（本人申请）与智能体 Key（应用创建）。每把 Key 在用户中心有一个
                  主体（subject_uid），授权授给它，网关判权时以它作 X-Auth-Uid
    mcp_data_object  在用户中心登记过的数据对象（McpServer、McpTool），授权据此知道要不要先登记
    mcp_audit     管理动作的审计（不记 Key 原文、上游凭据）

各表归哪个领域见 c4-model/mcpgateway/code-domains.html：服务目录 mcp_service、mcp_tool；API Key
mcp_api_key；授权 mcp_data_object；管理审计 mcp_audit 是共享内核。

★ 自增 id + uuid 逻辑主键；关联与 API 一律用 uuid（字段名 xxx_uuid）。
★ 多租户（迁移 g0003）：表都归租户（TenantOwned），查询按当前租户自动过滤；服务名在租户内
  唯一，「公有」只对本租户公有。数据面先按 Key 认出租户，再在这个租户里找服务，没有再找平台服务。
★ 平台服务单独两张表（迁移 g0005），不是租户表里 tenant_uuid 为空：租户隔离库要求租户表的
  tenant_uuid 非空、查询都按租户过滤。平台表不继承 TenantOwned，在哪个租户里都查得到。
★ 不建外键（与其它服务一致）：引用完整性由 service 层保证。
★ 服务没有删除：服务名是工具名前缀、用户中心里的数据标识、智能体配置里的引用，
  停用后也不能复用。
★ 上游凭据、智能体 Key 原文交 KMS 加密存（kms.py）：网关调上游要用凭据原文，Atlas 要取 Key 原文。
  认 Key 只按原文的摘要。旧列（明文）只在迁移期间读，命令行 kms-migrate 搬到新列，下个版本删。
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, ClassVar
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_servicekit import JSONType, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Index,
    LargeBinary,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.schema import SchemaItem

from ..keys.owner import KeyOwner
from ..keys.secret import KeySecret
from ..upstream.credentials import UpstreamCredential
from ..upstream.spec import ToolBinding, UpstreamSpec

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "pk": "pk_%(table_name)s",
}

#: 服务类型：mcp = 代理已有的 MCP Server；rest / grpc = 把接口转换成 MCP 工具
SERVICE_KINDS = ("mcp", "rest", "grpc")
VISIBILITIES = ("public", "private")
SERVICE_STATUSES = ("enabled", "disabled")
#: 副作用：对应 MCP 工具注解（read = readOnlyHint，destructive = destructiveHint）
EFFECTS = ("read", "write", "destructive")
TOOL_STATUSES = ("active", "disabled")
KEY_TYPES = ("user", "client")
#: 用户中心里的数据编码：只表达语义，不带应用名
DATA_SERVER = "McpServer"
DATA_TOOL = "McpTool"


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
    """服务的列和行为。租户的服务（McpService）和平台服务（McpPlatformService）共用。"""

    #: 平台服务：不属于任何租户，所有租户可见，只能由运维命令行登记和修改
    platform: ClassVar[bool] = False

    #: 租户内唯一（平台服务的名字全平台保留）
    name: Mapped[str] = mapped_column(String(24), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    #: public = 任何有效的 Key 都能用全部工具；private = 按授给 Key 的数据权限
    visibility: Mapped[str] = mapped_column(String(8), default="private", nullable=False)
    #: 连接（不含凭据）。mcp: {url, transport}；rest: {base_url, spec_url}；
    #: grpc: {address, tls, discovery, service}
    connection: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    #: 上游凭据里不保密的部分：{type, key, where, user, token_url, scope, cert}
    credential: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    #: 上游凭据里保密的那个值（Token、密码、client_secret、私钥 …）的 KMS 密文（mcp.upstream）。
    #: 不回显
    credential_secret_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 保密值的末 4 位（页面显示 ••••末 4 位）
    credential_tail: Mapped[str] = mapped_column(String(8), default="", nullable=False)
    #: 旧列：保密值的明文。只在迁移到 KMS 期间读（新列为空时），kms-migrate 搬走；下个版本删
    credential_secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: gRPC：方法发现得到的 FileDescriptorSet（序列化）。调用时据此构造请求、解析响应
    descriptor: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    #: 向上游传递调用者身份（X-Auth-Uid = Key 的 uid，X-Uid = 使用者）
    pass_identity: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="enabled", nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    # ── MCP 代理：从上游拉取工具定义
    #: 最近一次拉取的时间（成功或失败都推进，失败时 fetch_error 非空、工具定义保持旧的）
    fetched_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    fetch_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 全部在册工具指纹的哈希：任何一个工具的任何字段变了，它就变
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 多副本只让一个去拉：领到的时间（租约，见 registry.claim_due）
    refresh_claimed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    def upstream_spec(self, *, descriptor: bytes | None = None) -> UpstreamSpec:
        """交给上游接入的连接、凭据和描述（它不认识这张表）。descriptor：发现时用别的描述文件。"""
        return UpstreamSpec(
            kind=self.kind,
            connection=dict(self.connection or {}),
            credential=UpstreamCredential.of(
                self.credential,
                None if self.credential_secret_kms else self.credential_secret,
                sealed=self.credential_secret_kms,
            ),
            descriptor=descriptor if descriptor is not None else self.descriptor,
            platform=self.platform,
        )


def _service_rules(*unique: str) -> tuple[SchemaItem, ...]:
    """两张服务表一样的约束。★ 每张表各建一份：约束对象只能属于一张表。"""
    return (
        UniqueConstraint(*unique),
        CheckConstraint("kind IN ('mcp','rest','grpc')", name="kind"),
        CheckConstraint("visibility IN ('public','private')", name="visibility"),
        CheckConstraint("status IN ('enabled','disabled')", name="status"),
    )


class McpService(TenantOwned, _ServiceColumns, _Row, Base):
    __tablename__ = "mcp_service"
    __table_args__ = _service_rules("tenant_uuid", "name")


class McpPlatformService(_ServiceColumns, _Row, Base):
    """平台服务（例如知识库）：登记一次，所有租户可见；都是公开的，不在用户中心登记数据对象。"""

    __tablename__ = "mcp_platform_service"
    platform: ClassVar[bool] = True
    __table_args__ = _service_rules("name")


class _ToolColumns:
    """工具的列和行为。租户服务的工具（McpTool）和平台服务的工具（McpPlatformTool）共用。"""

    service_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 发给上游 / 模型看到的名字（模型侧是「服务名__工具名」）
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    #: MCP 线上格式的参数定义。REST / gRPC 的由映射算出（registry 保存时写入）
    input_schema: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    #: MCP 线上格式的注解。MCP 代理取上游的；REST / gRPC 由副作用算出
    annotations: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    effect: Mapped[str] = mapped_column(String(16), default="write", nullable=False)
    #: rest: {method, path, params: [...], pick, limit_kb}；
    #: grpc: {method, stream, request, response}；
    #: mcp: None
    mapping: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    #: disabled = 管理员停用：对所有 Key 都不可用，和授权无关
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    #: 定义指纹（definitions.digest_of）：Atlas 据此提示定义变化
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    #: 不能用的原因（工具名不合规、参数定义不是对象）。非空 = 不可用
    issues: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    #: 变化前的一版：{description, input_schema, annotations, digest}
    previous: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: MCP 代理：上游最近一次完整拉取里没有它 = 已删除。留着行，管理端要显示删了哪些
    removed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    def callable(self) -> bool:
        """可用 = 启用、没被删除、没有不合规的原因。"""
        return self.status == "active" and self.removed_at is None and not self.issues

    def binding(self) -> ToolBinding:
        """交给上游接入的「怎么调」。"""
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


#: 租户的服务或平台服务；租户服务的工具或平台服务的工具（列和行为一样）
AnyService = McpService | McpPlatformService
AnyTool = McpTool | McpPlatformTool


class ApiKey(TenantOwned, _Row, Base):
    """一把 API Key。

    用户 Key：一人一把（user_uuid 唯一），本人申请，给外部客户端用。
    智能体 Key：client_type + client_code 唯一，应用调接口创建（Atlas 新建智能体时），
               管理员也能在页面上为还没有 Key 的智能体补申请。

    ★ Key 本身是权限主体：subject_uid 是它在用户中心的主体（数字员工），授权授给它。
      重置只换原文，subject_uid 和授权不变。
    ★ 认 Key 只按原文的摘要。智能体 Key 的原文交 KMS 加密存（mcp.client-key）：Atlas 要取原文去调
      网关；用户 Key 只在申请、重置时把原文返回一次，不存原文。
    """

    __tablename__ = "mcp_api_key"

    key_type: Mapped[str] = mapped_column(String(16), nullable=False)
    #: 用户 Key 的持有人（用户中心 uid）
    user_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 客户端类型（Agent）与编码（智能体 id）
    client_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    client_code: Mapped[str | None] = mapped_column(String(128), nullable=True)
    #: 展示用：用户 Key 是持有人姓名，智能体 Key 是智能体名称（随改名同步）
    name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    subject_uid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    #: 原文的摘要（KeySecret.digest）：数据面只按它认 Key
    secret_digest: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    #: 原文末 4 位（页面显示 mk-…末 4 位）
    secret_tail: Mapped[str] = mapped_column(String(8), default="", nullable=False)
    #: 智能体 Key 原文的 KMS 密文（mcp.client-key）；用户 Key 为空
    secret_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 旧列：原文明文。只在迁移到 KMS 期间读（新列为空时），kms-migrate 搬走；下个版本删
    secret: Mapped[str | None] = mapped_column(String(80), unique=True, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    #: 最近一次生成原文的时间（申请、重置）
    rotated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    @classmethod
    def of(cls, owner: KeyOwner, name: str) -> ApiKey:
        """一把新 Key，还没有原文（rotate 生成）、没有主体。"""
        return cls(
            uuid=uuid7(),
            key_type=owner.key_type,
            user_uuid=owner.user_uuid,
            client_type=owner.client_type,
            client_code=owner.client_code,
            name=name[:200],
        )

    @property
    def owner(self) -> KeyOwner:
        return KeyOwner(self.key_type, self.user_uuid, self.client_type, self.client_code)

    @property
    def target(self) -> str:
        """审计里的标识。"""
        return self.owner.target()

    def rotate(self) -> str:
        """生成新原文（申请、重置）：存摘要和末 4 位，旧原文立即失效，主体和授权不变。→ 新原文。

        智能体 Key 的原文由 ApiKeys 交 KMS 加密后写进 secret_kms。
        """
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


class McpDataObject(TenantOwned, _Row, Base):
    """在用户中心登记过的一条数据（授权领域的 DataObjectRegistry）。

    McpServer  一个服务一条，数据标识 = 服务名；登记服务时登记
    McpTool    一个工具一条，数据标识 = 服务名/工具名；第一次工具级授权时才登记

    ★ 授权本身都在用户中心；这张表只为不必逐个问用户中心「这个工具登记过没有」。
    """

    __tablename__ = "mcp_data_object"

    data_code: Mapped[str] = mapped_column(String(16), nullable=False)
    data_id: Mapped[str] = mapped_column(String(160), nullable=False)
    #: 所属服务（mcp_service.uuid）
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
