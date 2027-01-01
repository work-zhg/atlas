from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from atlas_servicekit import Said
from pydantic import BaseModel, Field

from ..access.scopes import GrantedScope, GrantScope
from ..catalog.definitions import SERVICE_NAME_PATTERN
from ..db.models import KeyStatus, KeyType, ToolStatus, Visibility
from ..upstream.credentials import CredentialType
from ..upstream.kinds import Effect, GrpcStream, ServiceKind

type MyScope = Literal["public", "all", "tools", "none", "no_key"]


class CredentialIn(BaseModel):
    """上游凭据。secret 留空 = 沿用原来的（类型没变时）。"""

    type: CredentialType = "none"
    key: str | None = None
    where: str | None = None
    user: str | None = None
    token_url: str | None = None
    scope: str | None = None
    cert: str | None = None
    secret: str | None = None


class DiscoverIn(BaseModel):
    kind: ServiceKind
    connection: dict[str, Any]
    credential: CredentialIn = CredentialIn()
    descriptor: str | None = None


class ServiceIn(DiscoverIn):
    name: str = Field(pattern=SERVICE_NAME_PATTERN)
    display_name: str = Field(default="", max_length=100)
    description: str = ""
    visibility: Visibility = "private"
    pass_identity: bool = True
    selected: list[str] = []


class ToolSpecIn(BaseModel):
    """登记文件里的一个工具（REST / gRPC 转换）。"""

    name: str = Field(min_length=1, max_length=128)
    description: str = ""
    effect: Effect = "read"
    mapping: dict[str, Any]


class ServiceSpecIn(BaseModel):
    """登记文件（deploy/server/mcp-*.yaml 的格式）：服务的字段 + 要挑的工具。"""

    kind: ServiceKind
    name: str = Field(pattern=SERVICE_NAME_PATTERN)
    display_name: str = Field(default="", max_length=100)
    description: str = ""
    visibility: Visibility = "private"
    pass_identity: bool = True
    connection: dict[str, Any]
    credential: CredentialIn = CredentialIn()
    selected: list[str] = []
    tools: list[ToolSpecIn] = []


class ProvisionIn(BaseModel):
    """开通新租户时应用替租户登记服务：owner 成为服务的所有者（一般是企业的首个管理员）。"""

    owner_uid: UUID
    service: ServiceSpecIn


class ProvisionOut(BaseModel):
    name: str
    created: bool


class ServicePatch(BaseModel):
    display_name: str | None = Field(default=None, max_length=100)
    description: str | None = None
    visibility: Visibility | None = None


class ConnectionIn(BaseModel):
    connection: dict[str, Any]
    pass_identity: bool = True


class ImportIn(BaseModel):
    selected: list[str] = Field(min_length=1)
    descriptor: str | None = None


class RediscoverIn(BaseModel):
    descriptor: str | None = None


class CredentialOut(BaseModel):
    type: CredentialType
    key: str | None = None
    where: str | None = None
    user: str | None = None
    token_url: str | None = None
    scope: str | None = None
    cert: str | None = None
    hint: str | None = None


class MyAccessOut(BaseModel):
    """当前用户在这个服务上：是不是所有者；他的用户 Key 能用到什么。"""

    owner: bool = False
    scope: MyScope = "none"
    tools: list[str] = []


class ServiceOut(BaseModel):
    name: str
    display_name: str
    description: str
    kind: ServiceKind
    visibility: Visibility
    enabled: bool
    connection: dict[str, Any]
    credential: CredentialOut
    pass_identity: bool
    created_by: str
    created_at: datetime
    updated_at: datetime
    fetched_at: datetime | None
    fetch_error: Said | None
    changed_at: datetime | None
    tool_count: int
    active_tool_count: int
    my: MyAccessOut = MyAccessOut()
    platform: bool = False


class ToolOut(BaseModel):
    name: str
    model_name: str | None
    description: str
    input_schema: dict[str, Any]
    annotations: dict[str, Any] | None
    effect: Effect
    mapping: dict[str, Any] | None
    status: ToolStatus
    issues: list[Said]
    digest: str
    changed_at: datetime | None
    previous: dict[str, Any] | None
    callable: bool


class ToolBriefOut(BaseModel):
    """授权时选工具用。"""

    name: str
    description: str
    effect: Effect
    status: ToolStatus


class ServiceDetailOut(ServiceOut):
    tools: list[ToolOut] = []
    removed_tools: list[str] = []
    can_manage: bool = False
    can_assign: bool = False


class DiscoveredToolOut(BaseModel):
    """发现结果的一项（登记前、重新导入时给管理员挑）。"""

    key: str
    name: str
    description: str
    effect: Effect
    input_schema: dict[str, Any]
    label: str
    stream: GrpcStream | None = None
    unsupported: Said | None = None
    issues: list[Said] = []
    exists: bool = False


class DiscoveredOut(BaseModel):
    kind: ServiceKind
    tools: list[DiscoveredToolOut]
    services: list[str] = []


class ToolIn(BaseModel):
    name: str
    description: str
    effect: Effect = "read"
    mapping: dict[str, Any]


class ToolPatch(BaseModel):
    description: str | None = None
    effect: Effect | None = None
    mapping: dict[str, Any] | None = None


class TryIn(BaseModel):
    key_id: UUID
    arguments: dict[str, Any] = {}


class RpcErrorOut(BaseModel):
    code: int
    message: Said
    data: dict[str, Any] = {}


class TryOut(BaseModel):
    """试调：result 和 error 二选一。"""

    result: dict[str, Any] | None = None
    error: RpcErrorOut | None = None
    trace_id: str | None = None


class TestOut(BaseModel):
    ok: bool
    detail: Said


class KeyRefOut(BaseModel):
    id: UUID
    key_type: KeyType
    name: str
    status: KeyStatus
    holder_uid: UUID | None
    client_code: str | None = None


class KeyGrantOut(BaseModel):
    key: KeyRefOut
    scope: GrantedScope
    tools: list[str] = []


class OwnerOut(BaseModel):
    user_id: str
    name: str


class ServerGrantsOut(BaseModel):
    owners: list[OwnerOut]
    keys: list[KeyGrantOut]


class GrantIn(BaseModel):
    scope: GrantScope
    tools: list[str] = []


class OwnerIn(BaseModel):
    user_id: UUID


class ServiceGrantIn(GrantIn):
    service: str


class KeyGrantsIn(BaseModel):
    """一次给一把 Key 配多个服务。只改列出来的服务；自己不是所有者的服务不能列。"""

    grants: list[ServiceGrantIn]


class ServiceScopeOut(BaseModel):
    service: str
    display_name: str
    scope: GrantedScope
    tools: list[str] = []


class KeyOut(BaseModel):
    """holder_uid 是这把 Key 绑定的用户中心身份。

    holder_active 为 false：绑定的账号已停用，Key 用不了；
    为空：没有绑定，或者暂时问不到用户中心。"""

    id: UUID
    key_type: KeyType
    user_uid: UUID | None
    client_type: str | None
    client_code: str | None
    name: str
    holder_uid: UUID | None
    holder_active: bool | None = None
    masked: str
    status: KeyStatus
    created_by: str
    created_at: datetime
    rotated_at: datetime
    grants: list[ServiceScopeOut] = []


class KeyPageOut(BaseModel):
    data: list[KeyOut]
    total: int


class KeySecretOut(KeyOut):
    secret: str


class ClientKeyIn(BaseModel):
    """holder_uid：这把 Key 绑定谁，智能体的数字员工。"""

    client_type: str = Field(min_length=1, max_length=64)
    client_code: str = Field(min_length=1, max_length=128)
    name: str = Field(default="", max_length=200)
    holder_uid: UUID


class ClientTypeOut(BaseModel):
    code: str
    apps: list[str]


class MetadataToolOut(BaseModel):
    name: str
    model_name: str | None
    description: str
    input_schema: dict[str, Any]
    annotations: dict[str, Any] | None
    read_only: bool
    effect: Effect
    digest: str
    issues: list[Said]
    status: Literal["ok", "invalid"]
    changed_at: datetime | None
    previous: dict[str, Any] | None


class MetadataServiceOut(BaseModel):
    name: str
    display_name: str
    description: str
    kind: ServiceKind
    visibility: Visibility
    enabled: bool
    platform: bool
    review_required: bool = False
    call_timeout_s: float | None = None
    fetched_at: datetime | None
    fetch_error: Said | None
    changed_at: datetime | None
    content_hash: str
    tools: list[MetadataToolOut]
    removed_tools: list[str] = []


class MetadataOut(BaseModel):
    services: list[MetadataServiceOut]


class InternalClientKeyIn(BaseModel):
    """holder_uid：这把 Key 绑定谁，智能体的数字员工。还没有 Key 时必须给；已经绑定的不能换。"""

    client_type: str = Field(min_length=1, max_length=64)
    client_code: str = Field(min_length=1, max_length=128)
    name: str = Field(default="", max_length=200)
    holder_uid: UUID | None = None


class ClientHoldersIn(BaseModel):
    """{客户端编码: 绑定的用户中心身份}，一次最多 500 个。"""

    client_type: str = Field(min_length=1, max_length=64)
    holders: dict[str, UUID] = Field(max_length=500)


class ClientHoldersOut(BaseModel):
    bound: int
    without_key: list[str]
    bound_to_other: list[str]


class UsableServiceOut(BaseModel):
    name: str
    tools: list[str]


class MeOut(BaseModel):
    """当前用户在 MCP 页面上能做什么。"""

    uid: str
    can_manage: bool
    owned_services: list[str]
    owns_all: bool
    has_key: bool
    public_url: str | None


class PersonOut(BaseModel):
    id: str
    name: str
    account: str


class InternalClientKeyOut(BaseModel):
    """key_uid 是这把 Key 自己的编号。"""

    client_type: str
    client_code: str
    name: str
    status: KeyStatus
    key: str | None = None
    key_uid: UUID
    servers: list[UsableServiceOut] = []
