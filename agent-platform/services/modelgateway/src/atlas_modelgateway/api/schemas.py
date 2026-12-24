"""管理接口、内部接口的请求和响应体。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from atlas_ucclient import GrantLevel
from pydantic import BaseModel, Field

from ..accounts import Health
from ..db.models import (
    AdoptionSource,
    CallStatus,
    KeyStatus,
    KeyType,
    MarketStatus,
    Visibility,
)
from ..shared.health import AccountIssue
from ..shared.kernel import Egress, Entry, ErrorCategory, Format, Interface, ThinkingSupport
from ..shared.params import ValueType

# ── 共用 ────────────────────────────────────────────────────────────────


#: degraded = 首选线路不可用，走备用；unavailable = 没有一条线路能用，调用会报错
type ModelStatus = Literal["available", "degraded", "unavailable", "disabled"]


#: own 本企业登记的 / market 从模型市场添加的（能力、价格、上游改不了，没有线路）
type ModelSource = Literal["own", "market"]

#: 普通用户为什么能选这个模型：公有的 / 授权给了他或他所在的部门
type ModelAccess = Literal["public", "granted"]

type GrantSubjectType = Literal["user", "dept"]

#: 参数的取值、可选值
type ParamValue = str | int | float | bool

type EffortCap = Literal["low", "medium", "high", "xhigh", "max"]


class GrantIn(BaseModel):
    subject_type: GrantSubjectType
    subject_id: str = Field(min_length=1, max_length=64)
    include_sub: bool = False


class GrantOut(BaseModel):
    id: str
    subject_type: GrantSubjectType
    subject_id: str
    subject_name: str = ""
    include_sub: bool = False
    permission: GrantLevel = "READ"


class GrantRevokedOut(BaseModel):
    #: 收回的授权编号
    revoked: str
    #: 有几把 Key 的可用模型跟着变了
    keys_updated: int


class ModelDeletedOut(BaseModel):
    #: 删掉的模型名
    deleted: str
    keys_updated: int


class ProviderOut(BaseModel):
    code: str
    name: str
    #: 提供哪些格式，第一个是推荐的
    formats: list[Format]
    #: 各格式的默认地址（空串 = 必须手填）
    endpoints: dict[str, str]
    can_balance: bool
    can_list_models: bool
    key_optional: bool
    needs_endpoint: bool
    overseas: bool
    hint: str = ""
    #: 加线路时默认选的参数写法
    param_style: str = "standard"


# ── 账号 ────────────────────────────────────────────────────────────────


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    provider: str = Field(min_length=1, max_length=64)
    endpoints: dict[str, str]
    #: 新建时必填（自部署可以空）；修改时不传 = 不改
    secret: str | None = Field(default=None, max_length=4000)
    egress: Egress = Egress.DIRECT
    first_content_timeout_s: int | None = Field(default=None, ge=10, le=3600)
    balance_alert: Decimal | None = Field(default=None, ge=0)
    remark: str = Field(default="", max_length=1000)
    enabled: bool = True


class AccountDraftTest(AccountIn):
    upstream_model: str | None = None


class AccountTestIn(BaseModel):
    upstream_model: str | None = None


class IssueOut(BaseModel):
    kind: AccountIssue
    since: datetime
    message: str = ""


class AccountOut(BaseModel):
    id: UUID
    name: str
    provider: str
    provider_name: str
    endpoints: dict[str, str]
    secret_masked: str | None
    egress: Egress
    first_content_timeout_s: int | None
    balance_alert: Decimal | None
    balance: Decimal | None
    balance_at: datetime | None
    remark: str
    enabled: bool
    status: Health
    issue: IssueOut | None = None
    cooling_routes: int = 0
    low_balance: bool = False
    routes: int = 0
    checked_at: datetime | None
    check_error: str
    created_by: str
    created_at: datetime


class ProbeStepOut(BaseModel):
    name: str
    ok: bool
    message: str = ""


class ProbeOut(BaseModel):
    ok: bool
    steps: list[ProbeStepOut]
    upstream_models: list[str] | None = None
    balance: Decimal | None = None


# ── 模型 ────────────────────────────────────────────────────────────────


class ParamSpecIO(BaseModel):
    """模型登记的一个参数（shared/params.py 的 ParamSpec）。

    通用参数只填 key 和要收窄的范围、默认值；定制参数（custom=true）还要填类型、写到上游请求的
    字段（field），可以限定只用于哪些账号的线路。"""

    key: str = Field(min_length=1, max_length=64)
    custom: bool = False
    type: ValueType = ValueType.STRING
    choices: list[ParamValue] = Field(default_factory=list, max_length=50)
    minimum: float | None = None
    maximum: float | None = None
    default: ParamValue | None = None
    label: str = Field(default="", max_length=50)
    description: str = Field(default="", max_length=500)
    field: str = Field(default="", max_length=200)
    accounts: list[str] = Field(default_factory=list, max_length=50)


class ParamOut(BaseModel):
    """给调用方（Atlas 编辑器）看的参数：不带上游字段和账号。"""

    key: str
    custom: bool = False
    type: ValueType
    label: str
    description: str = ""
    choices: list[ParamValue] | None = None
    #: 枚举每个取值给人看的说法（通用参数才有）
    choice_labels: dict[str, str] | None = None
    minimum: float | None = None
    maximum: float | None = None
    default: ParamValue | None = None


class CapsIO(BaseModel):
    #: 支持哪些接口：对话、向量、重排（至少一个）
    interfaces: list[Interface] = Field(default=[Interface.CHAT], min_length=1)
    vision: bool = False
    tools: bool = False
    thinking: ThinkingSupport = ThinkingSupport.NONE
    context_window: int | None = Field(default=None, ge=1)
    max_output: int | None = Field(default=None, ge=1)
    #: 登记的参数：登记了什么，调用方就能传什么（没登记的网关去掉）
    params: list[ParamSpecIO] = Field(default_factory=list, max_length=50)
    #: 历史里同一个上游模型产生的思考块：keep 带回 / strip 去掉
    history_thinking: Literal["keep", "strip"] = "strip"
    #: 关闭思考时力度最高到多少（再高上游会 400）；空 = 不限
    off_max_effort: EffortCap | None = None


class PriceIO(BaseModel):
    """元 / 百万 token。都不填 = 不计费；cache_write 不填 = 按输入价算。"""

    input: Decimal = Field(default=Decimal(0), ge=0)
    cache_hit: Decimal = Field(default=Decimal(0), ge=0)
    output: Decimal = Field(default=Decimal(0), ge=0)
    cache_write: Decimal | None = Field(default=None, ge=0)


class RouteIn(BaseModel):
    account_id: UUID
    #: 不填就和模型名一样
    upstream_model: str = Field(default="", max_length=200)
    priority: int = Field(default=1, ge=0, le=100)
    weight: int = Field(default=1, ge=1, le=1000)
    #: 参数写法（编码）；不填 = 账号供应商的默认写法
    param_style: str = Field(default="", max_length=64)


class ModelUpdate(BaseModel):
    display_name: str = Field(default="", max_length=100)
    visibility: Visibility = "private"
    description: str = Field(default="", max_length=2000)
    #: 不传 = 只登记对话接口、不登记参数（新建时）/ 不改（修改时）
    caps: CapsIO | None = None
    price: PriceIO = Field(default_factory=PriceIO)
    enabled: bool = True
    routes: list[RouteIn] = Field(min_length=1)


class ModelIn(ModelUpdate):
    name: str = Field(min_length=1, max_length=128)
    grants: list[GrantIn] = Field(default_factory=list)


class RouteOut(BaseModel):
    id: UUID
    account_id: UUID
    account_name: str
    provider: str
    upstream_model: str
    priority: int
    weight: int
    param_style: str = "standard"
    status: Health


class MarketAdoptionInfo(BaseModel):
    """从模型市场添加的模型在本企业的情况。"""

    adoption_id: UUID
    market_status: MarketStatus
    delist_reason: str | None = None
    #: 本企业是否停用了它
    adoption_enabled: bool = True
    adoption_source: AdoptionSource = "TENANT"
    #: 本企业的上限：每分钟几次、同时几个（None = 不限）
    rpm: int | None = None
    concurrency: int | None = None


class ModelOut(BaseModel):
    id: UUID
    name: str
    display_name: str
    visibility: Visibility
    description: str
    caps: CapsIO
    price: PriceIO
    enabled: bool
    status: ModelStatus
    routes: list[RouteOut] = Field(default_factory=list)
    #: 只给普通用户
    access: ModelAccess | None = None
    grants: list[GrantOut] | None = None
    #: 多少把 Key 勾选了它
    keys: int = 0
    source: ModelSource = "own"
    market: MarketAdoptionInfo | None = None


# ── 参数写法 ────────────────────────────────────────────────────────────


class GenericKeyOut(BaseModel):
    """一个通用参数：含义固定的那一套（模型登记时只能在它的范围里收窄）。"""

    key: str
    type: ValueType
    label: str
    description: str
    choices: list[str] | None = None
    choice_labels: dict[str, str] | None = None
    minimum: float | None = None
    maximum: float | None = None
    #: 没有自己的写法，只在别的参数的片段里当占位符（思考额度）
    placeholder_only: bool = False


class StyleIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=2000)
    #: 在哪个写法的基础上改；空 = 从头写
    base: str | None = Field(default=None, max_length=64)
    #: {格式: {通用参数: {取值或 "*": JSON 片段}}}
    templates: dict[str, Any] = Field(default_factory=dict)


class StyleCreate(StyleIn):
    code: str = Field(min_length=1, max_length=64)


class StyleOut(BaseModel):
    code: str
    name: str
    description: str
    base: str | None = None
    templates: dict[str, Any]
    builtin: bool = False
    updated_at: datetime | None = None


class ParamCatalogOut(BaseModel):
    """登记模型、加线路时要的：通用参数有哪些、有哪些写法可选。"""

    generic: list[GenericKeyOut]
    styles: list[StyleOut]


# ── Key ─────────────────────────────────────────────────────────────────


class KeyIn(BaseModel):
    label: str = Field(default="", max_length=100)
    models: list[str] = Field(default_factory=list)
    monthly_budget: Decimal | None = Field(default=None, ge=0)
    rpm: int | None = Field(default=None, ge=1)
    expires_at: datetime | None = None


class KeyUpdate(BaseModel):
    """只改传了的字段（显式传 null = 清掉这个限额）。"""

    label: str | None = Field(default=None, max_length=100)
    models: list[str] | None = None
    monthly_budget: Decimal | None = Field(default=None, ge=0)
    rpm: int | None = Field(default=None, ge=1)
    expires_at: datetime | None = None


class ClientKeyIn(KeyIn):
    client_type: str = Field(min_length=1, max_length=64)
    client_code: str = Field(min_length=1, max_length=128)
    name: str = Field(default="", max_length=200)


class BlockIn(BaseModel):
    reason: str = Field(default="", max_length=200)


#: Key 里勾选的模型还能不能用：disabled 模型停用了 / revoked 授权已收回 / missing 模型已删除
type KeyModelState = Literal["ok", "disabled", "revoked", "missing"]


class KeyModelOut(BaseModel):
    name: str
    display_name: str = ""
    state: KeyModelState


class KeyCapsOut(BaseModel):
    """管理员给个人 Key 定的上限；空 = 没定。"""

    monthly_budget: Decimal | None = None
    rpm: int | None = None
    expires_at: datetime | None = None


class KeyOut(BaseModel):
    id: UUID
    key_type: KeyType
    label: str
    #: 用户 Key 是持有人，客户端 Key 是对象名称
    name: str
    user_id: UUID | None = None
    client_type: str | None = None
    client_code: str | None = None
    models: list[KeyModelOut]
    status: KeyStatus
    block_reason: str = ""
    masked: str | None = None
    monthly_budget: Decimal | None = None
    rpm: int | None = None
    expires_at: datetime | None = None
    #: 个人 Key 才有
    caps: KeyCapsOut | None = None
    spent_this_month: Decimal = Decimal(0)
    last_used_at: datetime | None = None
    created_at: datetime
    rotated_at: datetime | None = None


class KeySecretOut(KeyOut):
    #: 原文：只在创建、重置时给这一次
    secret: str | None = None


class ClientTypeOut(BaseModel):
    code: str
    apps: list[str]
    default_public: bool


# ── 调用记录 ────────────────────────────────────────────────────────────


class CallOut(BaseModel):
    id: UUID
    started_at: datetime
    model: str
    key_id: UUID | None
    key_kind: str
    session: str | None
    entry_format: Entry
    status: CallStatus
    error_category: ErrorCategory | None
    attempts: list[dict[str, Any]]
    first_content_ms: int | None
    duration_ms: int
    input_tokens: int
    cache_write_tokens: int
    cache_hit_tokens: int
    output_tokens: int
    estimated: bool
    cost: Decimal
    notes: dict[str, Any]


class KeysPage(BaseModel):
    data: list[KeyOut]
    total: int


class CallsPage(BaseModel):
    data: list[CallOut]
    #: 下一页传 before=它；空 = 没有了
    next_before: datetime | None = None


class CallSummaryOut(BaseModel):
    group: str
    label: str = ""
    calls: int
    errors: int
    input: int
    cache_write: int
    cache_hit: int
    output: int
    cost: Decimal


# ── 内部接口（应用） ────────────────────────────────────────────────────


class InternalModelOut(BaseModel):
    name: str
    display_name: str
    #: 支持哪些接口
    interfaces: list[Interface] = Field(default=[Interface.CHAT])
    #: 登记的参数：编辑器按它显示要填的项，调用时只传这些 key
    params: list[ParamOut] = Field(default_factory=list)
    #: 第一条线路的供应商（只作展示）
    provider: str = ""
    max_input_tokens: int | None = None
    max_output_tokens: int | None = None
    supports_vision: bool = False
    capabilities: CapsIO = Field(default_factory=CapsIO)
    #: 应用替企业挑默认模型时只挑全员可选的
    visibility: Visibility = "private"
    source: ModelSource = "own"
    status: ModelStatus = "available"


#: pending_models = 待分配；blocked = 停用；no_models = 分配的模型都不可用了
type ClientKeyStatus = Literal["pending_models", "active", "blocked", "no_models"]


class MeOut(BaseModel):
    """当前用户在模型页面上能做什么。"""

    uid: str
    can_manage: bool
    #: 给外部客户端用的地址；没配公网地址为空
    gateway_url: str | None


class InternalClientKeyOut(BaseModel):
    client_type: str
    client_code: str
    name: str
    status: ClientKeyStatus
    #: 原文：只有 active 时给
    key: str | None = None
    models: list[InternalModelOut] = Field(default_factory=list)


class InternalCatalogOut(BaseModel):
    """已登记、可调用的全部模型（客户端 Key 还没分配时，编辑器先列它们）。"""

    models: list[InternalModelOut]
