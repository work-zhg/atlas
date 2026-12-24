"""共享内核：跨领域传递的值对象与摘要函数（c4-model/modelgateway/code-gateway-domains.html）。

★ 只有值对象和纯函数，不依赖任何业务领域或基础设施；管理平台、供应商层与模型网关共用。
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Protocol
from uuid import UUID

from .params import ParamSpec, ParamStyle, Rendered, render

__all__ = [
    "AccountRef",
    "Egress",
    "Entry",
    "ErrorCategory",
    "FailureKind",
    "Format",
    "GatewayError",
    "Interface",
    "ModelCaps",
    "ParamPlan",
    "PlainSecret",
    "Price",
    "RequestSummary",
    "Route",
    "Secret",
    "SecretUnavailable",
    "ThinkingSupport",
    "UpstreamFailure",
    "Usage",
    "key_digest",
]


def key_digest(secret: str) -> str:
    """API Key 原文的 SHA-256 十六进制摘要（随机长串无需慢哈希）。"""
    return hashlib.sha256(secret.encode()).hexdigest()


class Format(StrEnum):
    """请求和回答的格式（协议）。"""

    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    GOOGLE = "google"


class Entry(StrEnum):
    """调用方进的入口：按哪种格式读请求、写回答，线路的账号没有这种格式时能不能转换。"""

    #: /v1/messages：只走登记了 Anthropic 格式地址的线路，不转换
    ANTHROPIC = "anthropic"
    #: /v1/chat/completions、/v1/embeddings、/v1/rerank：只走 OpenAI 格式的线路，不转换
    OPENAI = "openai"
    #: /universal/v1/messages：按 Anthropic 格式传；账号没有 Anthropic 格式地址时转成它有的格式。
    #: 平台里的应用都用它，不用按模型判断该调哪个入口
    UNIVERSAL = "universal"

    @property
    def wire(self) -> Format:
        """按哪种格式读请求、写回答。"""
        return Format.OPENAI if self is Entry.OPENAI else Format.ANTHROPIC

    @property
    def converts(self) -> bool:
        return self is Entry.UNIVERSAL


class Interface(StrEnum):
    """调用方调的是哪个接口；模型登记时勾它支持哪些（登记了才能调，和参数同一条规则）。"""

    CHAT = "chat"
    EMBEDDING = "embedding"
    RERANK = "rerank"

    @property
    def label(self) -> str:
        return {Interface.CHAT: "对话", Interface.EMBEDDING: "向量", Interface.RERANK: "重排"}[self]


class Egress(StrEnum):
    DIRECT = "direct"
    PROXY = "proxy"


class ThinkingSupport(StrEnum):
    NONE = "none"
    #: 能思考，也能关
    OPTIONAL = "optional"
    #: 思考关不掉
    ALWAYS_ON = "always_on"


@dataclass(frozen=True)
class ModelCaps:
    """模型对调用方承诺的能力和行为：管理员登记时填，模型清单原样返回。

    interfaces       支持哪些接口（对话 / 向量 / 重排）：没勾的接口调了直接拒绝
    params           支持哪些参数、可选值或范围、默认值（shared/params.py 的 ParamSpec）
    history_thinking 历史里同一个上游模型产生的思考块带回（keep）还是去掉（strip）
    off_max_effort   关闭思考时力度最高到多少（再高上游会 400）；None = 不限
    thinking         思考能不能关（给调用方看：关不掉的模型要给思考留出最大输出）

    ★ 没登记的能力一律按「不支持」，没登记的参数一律不传。
    """

    interfaces: frozenset[Interface] = frozenset({Interface.CHAT})
    vision: bool = False
    tools: bool = False
    thinking: ThinkingSupport = ThinkingSupport.NONE
    context_window: int | None = None
    max_output: int | None = None
    params: tuple[ParamSpec, ...] = ()
    history_thinking: Literal["keep", "strip"] = "strip"
    off_max_effort: str | None = None

    def serves(self, interface: Interface) -> bool:
        return interface in self.interfaces

    def to_json(self) -> dict[str, object]:
        return {
            "interfaces": sorted(i.value for i in self.interfaces),
            "vision": self.vision,
            "tools": self.tools,
            "thinking": self.thinking.value,
            "context_window": self.context_window,
            "max_output": self.max_output,
            "params": [p.to_json() for p in self.params],
            "history_thinking": self.history_thinking,
            "off_max_effort": self.off_max_effort,
        }

    def public_json(self) -> dict[str, object]:
        """给调用方看的：参数只给 key、类型、范围、默认值（不给写到上游的字段、适用的线路）。"""
        return {**self.to_json(), "params": [p.describe() for p in self.params]}

    @classmethod
    def from_json(cls, raw: Mapping[str, object] | None) -> ModelCaps:
        raw = raw or {}

        def _opt_int(value: object) -> int | None:
            return int(value) if isinstance(value, int | str) and str(value).isdigit() else None

        known = {i.value for i in Interface}
        listed = raw.get("interfaces")
        interfaces = frozenset(
            Interface(str(v)) for v in (listed if isinstance(listed, list) else []) if v in known
        )
        params = raw.get("params")
        history = raw.get("history_thinking")
        off_max = raw.get("off_max_effort")
        return cls(
            interfaces=interfaces or frozenset({Interface.CHAT}),
            vision=bool(raw.get("vision", False)),
            tools=bool(raw.get("tools", False)),
            thinking=ThinkingSupport(str(raw.get("thinking") or ThinkingSupport.NONE.value)),
            context_window=_opt_int(raw.get("context_window")),
            max_output=_opt_int(raw.get("max_output")),
            params=tuple(
                ParamSpec.from_json(p)
                for p in (params if isinstance(params, list) else [])
                if isinstance(p, Mapping)
            ),
            history_thinking="keep" if history == "keep" else "strip",
            off_max_effort=str(off_max) if off_max else None,
        )


@dataclass(frozen=True)
class Price:
    """模型的对内统一价：元 / 百万 token。cache_write 未单独设时按输入价算。都是 0 = 不计费。"""

    input: Decimal = Decimal(0)
    cache_hit: Decimal = Decimal(0)
    output: Decimal = Decimal(0)
    cache_write: Decimal | None = None

    @property
    def effective_cache_write(self) -> Decimal:
        return self.input if self.cache_write is None else self.cache_write

    @property
    def billable(self) -> bool:
        return bool(self.input or self.cache_hit or self.output or self.cache_write)

    def to_json(self) -> dict[str, str]:
        out = {
            "input": str(self.input),
            "cache_hit": str(self.cache_hit),
            "output": str(self.output),
        }
        if self.cache_write is not None:
            out["cache_write"] = str(self.cache_write)
        return out

    @classmethod
    def from_json(cls, raw: Mapping[str, object] | None) -> Price:
        raw = raw or {}
        cw = raw.get("cache_write")
        return cls(
            input=Decimal(str(raw.get("input") or 0)),
            cache_hit=Decimal(str(raw.get("cache_hit") or 0)),
            output=Decimal(str(raw.get("output") or 0)),
            cache_write=Decimal(str(cw)) if cw is not None and str(cw) != "" else None,
        )


@dataclass(frozen=True)
class RequestSummary:
    """读写器从请求里读出的共同信息：后面的共用步骤只看它，不看请求是哪种格式。"""

    model: str
    interface: Interface = Interface.CHAT
    stream: bool = False
    session_key: str | None = None
    #: 调用方要的参数：标准协议字段读成的通用 key，再用请求体里的 params 覆盖（shared/params.py）
    params: Mapping[str, Any] = field(default_factory=dict)
    #: 调用方要的最大输出（max_tokens）
    max_output: int | None = None
    has_images: bool = False
    #: 含二进制文档块（PDF 等）：不能在不支持文档块的上游格式（如 OpenAI）上静默丢弃
    has_documents: bool = False
    has_tools: bool = False
    approx_input_tokens: int = 0
    #: 历史里思考块的来源标记（ThinkingProvenance 打的）；没有标记的思考块不在这里
    thinking_stamps: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ParamPlan:
    """这条线路上参数怎么发：能力与参数算出来，读写器、转换器照着改请求。

    params 是按登记过滤、补默认值之后要发的参数；选好上游格式后用这条线路的写法渲染（fragment），
    并进上游请求。
    """

    upstream_model: str
    params: Mapping[str, Any] = field(default_factory=dict)
    #: 这条线路的写法（已经合上了基础写法）
    style: ParamStyle | None = None
    #: 定制参数写到上游请求的哪个字段
    custom_fields: Mapping[str, str] = field(default_factory=dict)
    max_output: int | None = None
    #: 历史里的思考块要不要去掉（换了上游，或这个上游不收）
    strip_history_thinking: bool = False
    #: 这次回答里思考块的来源标记
    stamp: str = ""
    #: 每一条决定的说明，进调用记录
    notes: tuple[str, ...] = ()

    def fragment(self, fmt: Format) -> Rendered:
        """按上游格式渲染要并进请求的参数。"""
        return render(self.params, self.style, fmt.value, self.custom_fields)


class SecretUnavailable(RuntimeError):
    """取不到账号密钥：KMS 连不上、没给这一项操作、版本停用了、密文解不开。"""


class Secret(Protocol):
    """账号密钥：发请求的那一刻才取明文（KMS 的密文在这时解，见 kms.py）。"""

    async def reveal(self) -> str: ...


@dataclass(frozen=True)
class PlainSecret:
    """已经是明文的密钥：保存前测试连接时填的、迁移期间从旧列解出来的。"""

    value: str = field(repr=False)

    async def reveal(self) -> str:
        return self.value


@dataclass(frozen=True)
class AccountRef:
    """线路上的账号：发请求要用的全部东西。密钥用到时才取（Secret.reveal），明文不进配置快照。"""

    uuid: UUID
    provider: str
    #: 按格式登记的地址；可以两种格式都有（同一把密钥）
    endpoints: Mapping[Format, str]
    secret: Secret = field(repr=False)
    egress: Egress = Egress.DIRECT
    #: 等第一段内容的超时；None = 用网关默认
    first_content_timeout_s: float | None = None
    enabled: bool = True


@dataclass(frozen=True)
class Route:
    """模型 → 某个账号里的某个上游模型。style 是这条线路的参数写法（已经合上了基础写法）。"""

    uuid: UUID
    model: str
    account: AccountRef
    upstream_model: str
    priority: int = 1
    weight: int = 1
    style: ParamStyle | None = None


@dataclass(frozen=True)
class Usage:
    """统一的四项用量：输入（没命中缓存的部分）、缓存写入、缓存命中、输出（含思考）。"""

    input: int = 0
    cache_write: int = 0
    cache_hit: int = 0
    output: int = 0
    estimated: bool = False

    def merge(self, newer: Usage) -> Usage:
        """流式回答的用量分几段给（开头给输入、结尾给输出），后到的非零值覆盖先到的。"""
        return Usage(
            input=newer.input or self.input,
            cache_write=newer.cache_write or self.cache_write,
            cache_hit=newer.cache_hit or self.cache_hit,
            output=newer.output or self.output,
            estimated=self.estimated or newer.estimated,
        )

    @property
    def empty(self) -> bool:
        return not (self.input or self.cache_write or self.cache_hit or self.output)

    def as_estimated(self) -> Usage:
        return replace(self, estimated=True)


class FailureKind(StrEnum):
    """上游失败的种类：供应商方言按各家的写法归类，线路只看种类、不看状态码。"""

    BAD_REQUEST = "bad_request"
    #: 输入超过了上游模型的上下文长度
    CONTEXT_LENGTH_EXCEEDED = "context_length_exceeded"
    RATE_LIMITED = "rate_limited"
    #: 过载、服务出错、连不上、等不到第一段内容
    OVERLOADED = "overloaded"
    AUTH_FAILED = "auth_failed"
    NO_BALANCE = "no_balance"


@dataclass(frozen=True)
class UpstreamFailure:
    kind: FailureKind
    message: str
    #: 原始状态码，只记录、不判断；连不上、超时为 None
    status: int | None = None
    retry_after_s: float | None = None
    #: 还没向调用方写出任何内容（提交点之前）
    before_commit: bool = True
    #: 请求有误时原样返回给调用方的错误体
    body: bytes | None = None
    #: 超时（等不到回答、等不到第一段内容）：全部线路都这样时归成 504
    timeout: bool = False


class ErrorCategory(StrEnum):
    """网关统一的错误类别（设计稿第 9 节）。"""

    KEY_INVALID = "key_invalid"
    MODEL_FORBIDDEN = "model_forbidden"
    BEYOND_CAPABILITY = "beyond_capability"
    #: 不转换的入口，模型却没有这种格式的线路
    FORMAT_UNSUPPORTED = "format_unsupported"
    BAD_REQUEST = "bad_request"
    #: 输入超过了模型的上下文长度。单独一类：调用方据此先压缩对话再重试，不用去认各家供应商的措辞。
    #: 名字和 OpenAI 的错误码一致，用 OpenAI 格式的调用方照标准的写法就认得
    CONTEXT_LENGTH_EXCEEDED = "context_length_exceeded"
    KEY_LIMIT = "key_limit"
    MODEL_BUSY = "model_busy"
    NO_ROUTE = "no_route"
    UPSTREAM_ERROR = "upstream_error"
    UPSTREAM_TIMEOUT = "upstream_timeout"
    INTERRUPTED = "interrupted"

    @property
    def label(self) -> str:
        """给人看的名字（报表里的「失败原因」）。"""
        return _LABELS[self]


_LABELS = {
    ErrorCategory.KEY_INVALID: "Key 无效",
    ErrorCategory.MODEL_FORBIDDEN: "没有这个模型的权限",
    ErrorCategory.BEYOND_CAPABILITY: "超出模型能力",
    ErrorCategory.FORMAT_UNSUPPORTED: "模型不支持这种格式",
    ErrorCategory.BAD_REQUEST: "请求有误",
    ErrorCategory.CONTEXT_LENGTH_EXCEEDED: "超过上下文长度",
    ErrorCategory.KEY_LIMIT: "Key 用到上限",
    ErrorCategory.MODEL_BUSY: "模型正忙（限流）",
    ErrorCategory.NO_ROUTE: "没有可用线路",
    ErrorCategory.UPSTREAM_ERROR: "供应商出错",
    ErrorCategory.UPSTREAM_TIMEOUT: "供应商超时",
    ErrorCategory.INTERRUPTED: "中途断开",
}

_STATUS = {
    ErrorCategory.KEY_INVALID: 401,
    ErrorCategory.MODEL_FORBIDDEN: 403,
    ErrorCategory.BEYOND_CAPABILITY: 400,
    ErrorCategory.FORMAT_UNSUPPORTED: 400,
    ErrorCategory.BAD_REQUEST: 400,
    ErrorCategory.CONTEXT_LENGTH_EXCEEDED: 400,
    ErrorCategory.KEY_LIMIT: 429,
    ErrorCategory.MODEL_BUSY: 429,
    ErrorCategory.NO_ROUTE: 503,
    ErrorCategory.UPSTREAM_ERROR: 502,
    ErrorCategory.UPSTREAM_TIMEOUT: 504,
    ErrorCategory.INTERRUPTED: 502,
}


class GatewayError(Exception):
    """网关给调用方的错误：类别 + 一句能直接给用户看的话。

    no_retry：网关已经换过线路仍然失败，告诉 SDK 不要再自动重试（响应头 x-should-retry: false）。
    """

    def __init__(
        self,
        category: ErrorCategory,
        message: str,
        *,
        status: int | None = None,
        no_retry: bool = False,
        retry_after_s: float | None = None,
        upstream_body: bytes | None = None,
        detail: str = "",
    ) -> None:
        super().__init__(message)
        self.category = category
        self.message = message
        self.status = status or _STATUS[category]
        self.no_retry = no_retry
        self.retry_after_s = retry_after_s
        #: 请求有误时，上游原样的错误体
        self.upstream_body = upstream_body
        #: 只给管理员看的原因（进调用记录，不给调用方）
        self.detail = detail

    @classmethod
    def context_length_exceeded(cls, reason: str, *, detail: str = "") -> GatewayError:
        """★ 开头这句英文不能改：Claude Code 这类现成的客户端认的是它，认出来才会压缩后重试。"""
        return cls(
            ErrorCategory.CONTEXT_LENGTH_EXCEEDED,
            f"prompt is too long（输入超过了模型的上下文长度）：{reason}",
            detail=detail,
        )
