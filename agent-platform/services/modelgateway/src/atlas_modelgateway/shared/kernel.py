from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Protocol
from uuid import UUID

from ..i18n import t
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
    return hashlib.sha256(secret.encode()).hexdigest()


class Format(StrEnum):
    """请求和回答的格式（协议）。"""

    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    GOOGLE = "google"


class Entry(StrEnum):
    """调用方进的入口：按哪种格式读请求、写回答，线路的账号没有这种格式时能不能转换。"""

    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    UNIVERSAL = "universal"

    @property
    def wire(self) -> Format:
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
        return _INTERFACE_LABELS[self]


_INTERFACE_LABELS = {
    Interface.CHAT: t("interface.chat"),
    Interface.EMBEDDING: t("interface.embedding"),
    Interface.RERANK: t("interface.reranking"),
}


class Egress(StrEnum):
    DIRECT = "direct"
    PROXY = "proxy"


class ThinkingSupport(StrEnum):
    NONE = "none"
    OPTIONAL = "optional"
    ALWAYS_ON = "always_on"


@dataclass(frozen=True)
class ModelCaps:
    interfaces: frozenset[Interface] = frozenset({Interface.CHAT})
    vision: bool = False
    tools: bool = False
    thinking: ThinkingSupport = ThinkingSupport.NONE
    context_window: int | None = None
    max_output: int | None = None
    params: tuple[ParamSpec, ...] = ()
    history_thinking: Literal["keep", "strip"] = "strip"
    off_max_effort: str | None = None
    inline_notes: bool = False
    inline_tools: bool = False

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
            "inline_notes": self.inline_notes,
            "inline_tools": self.inline_tools,
        }

    def public_json(self) -> dict[str, object]:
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
            inline_notes=bool(raw.get("inline_notes", False)),
            inline_tools=bool(raw.get("inline_tools", False)),
        )


@dataclass(frozen=True)
class Price:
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
    model: str
    interface: Interface = Interface.CHAT
    stream: bool = False
    session_key: str | None = None
    params: Mapping[str, Any] = field(default_factory=dict)
    max_output: int | None = None
    has_images: bool = False
    has_documents: bool = False
    has_tools: bool = False
    approx_input_tokens: int = 0
    thinking_stamps: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ParamPlan:
    upstream_model: str
    params: Mapping[str, Any] = field(default_factory=dict)
    style: ParamStyle | None = None
    custom_fields: Mapping[str, str] = field(default_factory=dict)
    max_output: int | None = None
    strip_history_thinking: bool = False
    always_thinks: bool = False
    stamp: str = ""
    notes: tuple[str, ...] = ()

    def fragment(self, fmt: Format) -> Rendered:
        return render(self.params, self.style, fmt.value, self.custom_fields)


class SecretUnavailable(RuntimeError):
    pass


class Secret(Protocol):
    async def reveal(self) -> str: ...


@dataclass(frozen=True)
class PlainSecret:
    value: str = field(repr=False)

    async def reveal(self) -> str:
        return self.value


@dataclass(frozen=True)
class AccountRef:
    uuid: UUID
    provider: str
    endpoints: Mapping[Format, str]
    secret: Secret = field(repr=False)
    egress: Egress = Egress.DIRECT
    first_content_timeout_s: float | None = None
    enabled: bool = True


@dataclass(frozen=True)
class Route:
    uuid: UUID
    model: str
    account: AccountRef
    upstream_model: str
    priority: int = 1
    weight: int = 1
    style: ParamStyle | None = None


@dataclass(frozen=True)
class Usage:
    input: int = 0
    cache_write: int = 0
    cache_hit: int = 0
    output: int = 0
    estimated: bool = False

    def merge(self, newer: Usage) -> Usage:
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
    BAD_REQUEST = "bad_request"
    CONTEXT_LENGTH_EXCEEDED = "context_length_exceeded"
    RATE_LIMITED = "rate_limited"
    OVERLOADED = "overloaded"
    AUTH_FAILED = "auth_failed"
    NO_BALANCE = "no_balance"


@dataclass(frozen=True)
class UpstreamFailure:
    kind: FailureKind
    message: str
    status: int | None = None
    retry_after_s: float | None = None
    before_commit: bool = True
    body: bytes | None = None
    timeout: bool = False


class ErrorCategory(StrEnum):
    """网关统一的错误类别（设计稿第 9 节）。"""

    KEY_INVALID = "key_invalid"
    MODEL_FORBIDDEN = "model_forbidden"
    BEYOND_CAPABILITY = "beyond_capability"
    FORMAT_UNSUPPORTED = "format_unsupported"
    BAD_REQUEST = "bad_request"
    CONTEXT_LENGTH_EXCEEDED = "context_length_exceeded"
    KEY_LIMIT = "key_limit"
    MODEL_BUSY = "model_busy"
    NO_ROUTE = "no_route"
    UPSTREAM_ERROR = "upstream_error"
    UPSTREAM_TIMEOUT = "upstream_timeout"
    INTERRUPTED = "interrupted"

    @property
    def label(self) -> str:
        return _LABELS[self]


_LABELS = {
    ErrorCategory.KEY_INVALID: t("problem.keyInvalid"),
    ErrorCategory.MODEL_FORBIDDEN: t("problem.noModelAccess"),
    ErrorCategory.BEYOND_CAPABILITY: t("problem.beyondAbility"),
    ErrorCategory.FORMAT_UNSUPPORTED: t("problem.formatUnsupported"),
    ErrorCategory.BAD_REQUEST: t("problem.badRequest"),
    ErrorCategory.CONTEXT_LENGTH_EXCEEDED: t("problem.tooLong"),
    ErrorCategory.KEY_LIMIT: t("problem.keyLimit"),
    ErrorCategory.MODEL_BUSY: t("problem.busy"),
    ErrorCategory.NO_ROUTE: t("problem.noRoute"),
    ErrorCategory.UPSTREAM_ERROR: t("problem.vendorError"),
    ErrorCategory.UPSTREAM_TIMEOUT: t("problem.vendorTimeout"),
    ErrorCategory.INTERRUPTED: t("problem.interrupted"),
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
        self.upstream_body = upstream_body
        self.detail = detail

    @classmethod
    def context_length_exceeded(cls, reason: str, *, detail: str = "") -> GatewayError:
        return cls(
            ErrorCategory.CONTEXT_LENGTH_EXCEEDED,
            t("problem.promptTooLong", reason=reason),
            detail=detail,
        )
