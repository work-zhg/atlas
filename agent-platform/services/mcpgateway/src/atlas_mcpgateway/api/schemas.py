from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from atlas_servicekit import Said
from pydantic import BaseModel, Field

from ..access.service_scope import MemberKind
from ..catalog.definitions import SERVICE_NAME_PATTERN
from ..db.models import KeyStatus, ServiceStatus, ToolNews, ToolStatus, Visibility
from ..upstream.credentials import CredentialType
from ..upstream.kinds import Effect, GrpcStream, ServiceKind
from ..upstream.problems import ConnectProblem

type MyScope = Literal["public", "all", "tools", "none"]


class CredentialIn(BaseModel):
    type: CredentialType = "none"
    key: str | None = None
    where: str | None = None
    user: str | None = None
    token_url: str | None = None
    scope: str | None = None
    cert: str | None = None
    secret: str | None = None


class ConnectIn(BaseModel):
    """要接入的服务在哪。只填地址，别的由系统识别。

    address：MCP 地址、接口文档地址、gRPC 的 host:port。
    base_url：HTTP 接口的调用地址，接口文档里没有写时才要填。
    file：接口文档或 gRPC 描述文件的内容（base64），代替从地址上读。
    credential：空是没有给，服务要求时返回 CONNECT_FAILED，details.auth 是要哪种。"""

    kind: ServiceKind
    address: str = Field(default="", max_length=2000)
    base_url: str = Field(default="", max_length=2000)
    file: str | None = None
    credential: CredentialIn | None = None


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
    """name 是服务标识，只有草稿能改：启用以后它写在别的工具的配置里。"""

    name: str | None = Field(default=None, pattern=SERVICE_NAME_PATTERN)
    display_name: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    pass_identity: bool | None = None


class MoveIn(BaseModel):
    """换地址。沿用现在的凭据，连接成功才替换。"""

    address: str = Field(default="", max_length=2000)
    base_url: str = Field(default="", max_length=2000)
    file: str | None = None


class ImportIn(BaseModel):
    selected: list[str] = Field(min_length=1)
    file: str | None = None


class RediscoverIn(BaseModel):
    file: str | None = None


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
    """当前用户在这个服务上：是不是负责人；用自己的 API Key 能用到什么。"""

    owner: bool = False
    scope: MyScope = "none"
    tools: list[str] = []


class OwnerOut(BaseModel):
    user_id: str
    name: str


class FailingOut(BaseModel):
    """连接失败。凭据被拒绝一次就算，连不上连续三次才算；恢复以后自动清掉。"""

    problem: ConnectProblem
    text: Said
    since: datetime


class NewsOut(BaseModel):
    """同步带来的、管理员还没有确认过的变化，各有几个工具。

    added_off：新增的里面没有启用的；stopped：变成会删除数据，被自动停用的。"""

    added: int = 0
    added_off: int = 0
    changed: int = 0
    stopped: int = 0
    removed: int = 0


class ManageOut(BaseModel):
    """只给 MCP 管理员和负责人看的部分。"""

    connection: dict[str, Any]
    credential: CredentialOut
    pass_identity: bool
    people: int
    news: NewsOut


class ServiceOut(BaseModel):
    """agents：能使用它的智能体编号，everyone 为真时所有智能体和成员都能使用。

    manage 为空：当前用户不是管理员也不是负责人。"""

    name: str
    display_name: str
    description: str
    kind: ServiceKind
    status: ServiceStatus
    platform: bool = False
    everyone: bool
    agents: list[str] = []
    owners: list[OwnerOut] = []
    failing: FailingOut | None = None
    fetched_at: datetime | None
    tool_count: int
    active_tool_count: int
    my: MyAccessOut = MyAccessOut()
    manage: ManageOut | None = None
    created_at: datetime
    updated_at: datetime


class ToolOut(BaseModel):
    """描述分两段：scene 是企业补充的适用场景，description 是服务自己的说明，合起来给智能体看。

    mapping：对应的接口，不是管理员时为空。"""

    name: str
    scene: str
    description: str
    input_schema: dict[str, Any]
    effect: Effect
    status: ToolStatus
    callable: bool
    issues: list[Said]
    news: ToolNews | None = None
    changed_at: datetime | None
    mapping: dict[str, Any] | None = None


class ServiceDetailOut(ServiceOut):
    """removed_tools：服务去掉的、还没有确认过的工具；skipped：不支持转换的接口。"""

    tools: list[ToolOut] = []
    removed_tools: list[str] = []
    skipped: list[str] = []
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


class DescribeIn(BaseModel):
    """一次保存几处描述，没有给的不动。description 是服务说明，scenes 是 {工具名: 适用场景}。"""

    description: str | None = Field(default=None, max_length=2000)
    scenes: dict[str, Annotated[str, Field(max_length=300)]] = Field(default={}, max_length=500)


class ToolSwitchIn(BaseModel):
    tools: list[str] = Field(min_length=1, max_length=500)
    active: bool


class TryIn(BaseModel):
    arguments: dict[str, Any] = {}


class RpcErrorOut(BaseModel):
    code: int
    message: Said
    data: dict[str, Any] = {}


class TryOut(BaseModel):
    """试用：result 和 error 二选一。"""

    result: dict[str, Any] | None = None
    error: RpcErrorOut | None = None
    elapsed_ms: int = 0
    trace_id: str | None = None


class MemberIn(BaseModel):
    """id：智能体编号，或者用户中心的用户编号。tools 为空值是全部工具，以后新增并启用的也能使用。

    holder_uid：智能体的数字员工，智能体还没有 Key 时用它补建一把，要有「管理 MCP」权限。"""

    kind: MemberKind
    id: str = Field(min_length=1, max_length=128)
    name: str = Field(default="", max_length=200)
    tools: list[str] | None = None
    holder_uid: UUID | None = None


class MembersIn(BaseModel):
    """添加几个，或者改它们能用的工具；没有列出来的不动。"""

    members: list[MemberIn] = Field(min_length=1, max_length=200)


class EveryoneIn(BaseModel):
    """改成全企业时，已经添加的智能体和成员保留，改回来还在。"""

    everyone: bool


class MemberOut(BaseModel):
    kind: MemberKind
    id: str
    name: str
    tools: list[str] | None


class ScopeOut(BaseModel):
    """可用范围：全企业，或者指定的智能体和成员。can_edit 为假时只能看。"""

    everyone: bool
    members: list[MemberOut]
    owners: list[OwnerOut]
    can_edit: bool


class OwnerIn(BaseModel):
    user_id: UUID


class KeyOut(BaseModel):
    """成员自己的 API Key，只给 Claude Code 这样的外部工具用。

    holder_active 为假：账号已停用，Key 用不了；为空：暂时问不到用户中心。"""

    id: UUID
    user_uid: UUID
    name: str
    masked: str
    status: KeyStatus
    holder_active: bool | None = None
    created_at: datetime
    rotated_at: datetime


class KeyPageOut(BaseModel):
    data: list[KeyOut]
    total: int


class KeySecretOut(KeyOut):
    secret: str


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
    has_key: bool
    public_url: str | None


class PersonOut(BaseModel):
    id: str
    name: str
    account: str


class AgentRefOut(BaseModel):
    id: str
    name: str


class InternalClientKeyOut(BaseModel):
    """key_uid 是这把 Key 自己的编号。"""

    client_type: str
    client_code: str
    name: str
    status: KeyStatus
    key: str | None = None
    key_uid: UUID
    servers: list[UsableServiceOut] = []
