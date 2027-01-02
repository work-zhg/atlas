from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from atlas_base import localize_all
from atlas_servicekit import Said, SaidJSON
from atlas_ucclient import GrantLevel
from pydantic import BaseModel, BeforeValidator, Field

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

type Labels = Annotated[dict[str, str], BeforeValidator(localize_all)]

type ModelStatus = Literal["available", "degraded", "unavailable", "disabled"]


type ModelSource = Literal["own", "market"]

type WireProtocol = Literal["anthropic", "openai"]

type ModelAccess = Literal["public", "granted"]

type GrantSubjectType = Literal["user", "dept"]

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
    revoked: str
    keys_updated: int


class ModelDeletedOut(BaseModel):
    deleted: str
    keys_updated: int


class ProviderOut(BaseModel):
    code: str
    name: Said
    formats: list[Format]
    endpoints: dict[str, str]
    can_balance: bool
    can_list_models: bool
    key_optional: bool
    needs_endpoint: bool
    overseas: bool
    hint: Said = ""
    param_style: str = "standard"


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    provider: str = Field(min_length=1, max_length=64)
    endpoints: dict[str, str]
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
    message: Said = ""


class AccountOut(BaseModel):
    id: UUID
    name: str
    provider: str
    provider_name: Said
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
    check_error: Said
    created_by: str
    created_at: datetime


class ProbeStepOut(BaseModel):
    name: Said
    ok: bool
    message: Said = ""


class ProbeOut(BaseModel):
    ok: bool
    steps: list[ProbeStepOut]
    upstream_models: list[str] | None = None
    balance: Decimal | None = None


class ParamSpecIO(BaseModel):
    """模型登记的一个参数（shared/params.py 的 ParamSpec）。

    通用参数只填 key 和要收窄的范围、默认值；自定义参数（custom=true）还要填类型、写到上游请求的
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
    label: Said
    description: Said = ""
    choices: list[ParamValue] | None = None
    choice_labels: Labels | None = None
    minimum: float | None = None
    maximum: float | None = None
    default: ParamValue | None = None


class CapsIO(BaseModel):
    interfaces: list[Interface] = Field(default=[Interface.CHAT], min_length=1)
    vision: bool = False
    tools: bool = False
    thinking: ThinkingSupport = ThinkingSupport.NONE
    context_window: int | None = Field(default=None, ge=1)
    max_output: int | None = Field(default=None, ge=1)
    params: list[ParamSpecIO] = Field(default_factory=list, max_length=50)
    history_thinking: Literal["keep", "strip"] = "strip"
    off_max_effort: EffortCap | None = None
    inline_notes: bool = False
    inline_tools: bool = False


class PriceIO(BaseModel):
    """元 / 百万 token。都不填 = 不计费；cache_write 不填 = 按输入价算。"""

    input: Decimal = Field(default=Decimal(0), ge=0)
    cache_hit: Decimal = Field(default=Decimal(0), ge=0)
    output: Decimal = Field(default=Decimal(0), ge=0)
    cache_write: Decimal | None = Field(default=None, ge=0)


class RouteIn(BaseModel):
    account_id: UUID
    upstream_model: str = Field(default="", max_length=200)
    priority: int = Field(default=1, ge=0, le=100)
    weight: int = Field(default=1, ge=1, le=1000)
    param_style: str = Field(default="", max_length=64)


class ModelUpdate(BaseModel):
    display_name: str = Field(default="", max_length=100)
    visibility: Visibility = "private"
    description: str = Field(default="", max_length=2000)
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
    account_name: Said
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
    adoption_enabled: bool = True
    adoption_source: AdoptionSource = "TENANT"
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
    access: ModelAccess | None = None
    grants: list[GrantOut] | None = None
    keys: int = 0
    source: ModelSource = "own"
    market: MarketAdoptionInfo | None = None


class GenericKeyOut(BaseModel):
    """一个通用参数：含义固定的那一套（模型登记时只能在它的范围里收窄）。"""

    key: str
    type: ValueType
    label: Said
    description: Said
    choices: list[str] | None = None
    choice_labels: Labels | None = None
    minimum: float | None = None
    maximum: float | None = None
    placeholder_only: bool = False


class StyleIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=2000)
    base: str | None = Field(default=None, max_length=64)
    templates: dict[str, Any] = Field(default_factory=dict)


class StyleCreate(StyleIn):
    code: str = Field(min_length=1, max_length=64)


class StyleOut(BaseModel):
    code: str
    name: Said
    description: Said
    base: str | None = None
    templates: dict[str, Any]
    builtin: bool = False
    updated_at: datetime | None = None


class ParamCatalogOut(BaseModel):
    """登记模型、加线路时要的：通用参数有哪些、有哪些参数映射可选。"""

    generic: list[GenericKeyOut]
    styles: list[StyleOut]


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
    name: Said
    user_id: UUID | None = None
    client_type: str | None = None
    client_code: str | None = None
    models: list[KeyModelOut]
    status: KeyStatus
    block_reason: Said = ""
    masked: str | None = None
    monthly_budget: Decimal | None = None
    rpm: int | None = None
    expires_at: datetime | None = None
    caps: KeyCapsOut | None = None
    spent_this_month: Decimal = Decimal(0)
    last_used_at: datetime | None = None
    created_at: datetime
    rotated_at: datetime | None = None


class KeySecretOut(KeyOut):
    secret: str | None = None


class ClientTypeOut(BaseModel):
    code: str
    apps: list[str]
    default_public: bool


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
    attempts: list[SaidJSON]
    first_content_ms: int | None
    duration_ms: int
    input_tokens: int
    cache_write_tokens: int
    cache_hit_tokens: int
    output_tokens: int
    estimated: bool
    cost: Decimal
    notes: SaidJSON


class KeysPage(BaseModel):
    data: list[KeyOut]
    total: int


class CallsPage(BaseModel):
    data: list[CallOut]
    next_before: datetime | None = None


class CallSummaryOut(BaseModel):
    group: str
    label: Said = ""
    calls: int
    errors: int
    input: int
    cache_write: int
    cache_hit: int
    output: int
    cost: Decimal


class InternalModelOut(BaseModel):
    name: str
    display_name: str
    interfaces: list[Interface] = Field(default=[Interface.CHAT])
    params: list[ParamOut] = Field(default_factory=list)
    provider: str = ""
    protocol: WireProtocol | None = None
    max_input_tokens: int | None = None
    max_output_tokens: int | None = None
    supports_vision: bool = False
    capabilities: CapsIO = Field(default_factory=CapsIO)
    visibility: Visibility = "private"
    source: ModelSource = "own"
    status: ModelStatus = "available"


type ClientKeyStatus = Literal["pending_models", "active", "blocked", "no_models"]


class MeOut(BaseModel):
    """当前用户在模型页面上能做什么。"""

    uid: str
    can_manage: bool
    gateway_url: str | None


class InternalClientKeyOut(BaseModel):
    client_type: str
    client_code: str
    name: str
    status: ClientKeyStatus
    key: str | None = None
    models: list[InternalModelOut] = Field(default_factory=list)


class InternalCatalogOut(BaseModel):
    """已登记、可调用的全部模型（客户端 Key 还没分配时，编辑器先列它们）。"""

    models: list[InternalModelOut]
