from __future__ import annotations

import json
import time
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from enum import StrEnum
from typing import Any, Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from ..i18n import t
from ..shared.kernel import AccountRef, FailureKind, Format, UpstreamFailure, Usage
from .spec import AuthStyle, ProviderSpec

__all__ = ["Op", "ProviderDialect", "StandardDialect", "error_fields", "join_url"]

ANTHROPIC_VERSION = "2023-06-01"


class Op(StrEnum):
    MESSAGES = "messages"
    COUNT_TOKENS = "count_tokens"
    CHAT = "chat"
    EMBEDDINGS = "embeddings"
    RERANK = "rerank"
    MODELS = "models"
    GENERATE = "generate"
    STREAM_GENERATE = "stream_generate"


_PATHS: dict[tuple[Format, Op], str] = {
    (Format.ANTHROPIC, Op.MESSAGES): "/v1/messages",
    (Format.ANTHROPIC, Op.COUNT_TOKENS): "/v1/messages/count_tokens",
    (Format.ANTHROPIC, Op.MODELS): "/v1/models",
    (Format.OPENAI, Op.CHAT): "/chat/completions",
    (Format.OPENAI, Op.EMBEDDINGS): "/embeddings",
    (Format.OPENAI, Op.RERANK): "/rerank",
    (Format.OPENAI, Op.MODELS): "/models",
    (Format.GOOGLE, Op.GENERATE): "/models/{model}:generateContent",
    (Format.GOOGLE, Op.STREAM_GENERATE): "/models/{model}:streamGenerateContent?alt=sse",
    (Format.GOOGLE, Op.MODELS): "/models",
}


def join_url(base: str, path: str, model: str = "") -> str:
    base = base.replace("{model}", model)
    path = path.replace("{model}", model)
    b, p = urlsplit(base), urlsplit(path)
    query = parse_qsl(b.query, keep_blank_values=True) + parse_qsl(p.query, keep_blank_values=True)
    return urlunsplit((b.scheme, b.netloc, b.path.rstrip("/") + p.path, urlencode(query), ""))


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _dig(data: Any, path: str) -> Any:
    for part in path.split("."):
        if isinstance(data, list) and part.isdigit() and int(part) < len(data):
            data = data[int(part)]
        elif isinstance(data, Mapping):
            data = data.get(part)
        else:
            return None
    return data


def _json(body: bytes | Mapping[str, Any] | None) -> Any:
    if body is None or isinstance(body, Mapping):
        return body
    try:
        return json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return None


def error_fields(body: bytes | Mapping[str, Any] | None) -> tuple[str, str, str]:
    data = _json(body)
    if not isinstance(data, Mapping):
        text = body.decode("utf-8", "replace") if isinstance(body, bytes) else ""
        return "", "", text[:300]
    err = data.get("error", data)
    if isinstance(err, str):
        return "", "", err[:300]
    if not isinstance(err, Mapping):
        return "", "", ""
    kind = str(err.get("type") or err.get("status") or "")
    code = str(err.get("code") or "")
    message = str(err.get("message") or "")
    return kind, code, message[:300]


_CONTEXT_CODES = frozenset({"context_length_exceeded", "exceed_context_size_error"})
_CONTEXT_PHRASES = (
    "prompt is too long",
    "maximum context length",
    "context window",
    "exceeds the maximum number of tokens",
    "exceeded model token limit",
)


def _context_exceeded(kind: str, code: str, message: str) -> bool:
    if _CONTEXT_CODES & {kind.lower(), code.lower()}:
        return True
    text = message.lower()
    return any(phrase in text for phrase in _CONTEXT_PHRASES)


def _retry_after(headers: Mapping[str, str]) -> float | None:
    lower = {k.lower(): v for k, v in headers.items()}
    if raw := lower.get("retry-after-ms"):
        try:
            return max(float(raw) / 1000, 0.0)
        except ValueError:
            pass
    raw = lower.get("retry-after")
    if not raw:
        return None
    try:
        return max(float(raw), 0.0)
    except ValueError:
        try:
            return max(parsedate_to_datetime(raw).timestamp() - time.time(), 0.0)
        except (TypeError, ValueError):
            return None


class ProviderDialect(Protocol):
    spec: ProviderSpec

    def auth(self, fmt: Format, secret: str) -> dict[str, str]: ...

    def url(self, fmt: Format, base: str, op: Op, model: str = "") -> str: ...

    def usage(self, fmt: Format, raw: Mapping[str, Any]) -> Usage: ...

    def reasoning(self, delta: Mapping[str, Any]) -> str | None: ...

    def classify(
        self,
        status: int | None,
        headers: Mapping[str, str],
        body: bytes | Mapping[str, Any] | None,
    ) -> UpstreamFailure: ...

    async def balance(self, account: AccountRef, client: httpx.AsyncClient) -> Decimal | None: ...

    async def list_models(
        self, account: AccountRef, client: httpx.AsyncClient
    ) -> list[str] | None: ...


class StandardDialect:
    def __init__(self, spec: ProviderSpec) -> None:
        self.spec = spec

    def auth(self, fmt: Format, secret: str) -> dict[str, str]:
        if not secret:
            return {}
        match self.spec.auth_style(fmt):
            case AuthStyle.X_API_KEY:
                return {"x-api-key": secret, "anthropic-version": ANTHROPIC_VERSION}
            case AuthStyle.API_KEY_HEADER:
                return {"api-key": secret}
            case AuthStyle.GOOG_API_KEY:
                return {"x-goog-api-key": secret}
            case _:
                return {"Authorization": f"Bearer {secret}"}

    def url(self, fmt: Format, base: str, op: Op, model: str = "") -> str:
        path = _PATHS.get((fmt, op))
        if path is None:
            raise ValueError(t("route.noOperation", format=str(fmt), op=str(op)))
        return join_url(base, path, model)

    def usage(self, fmt: Format, raw: Mapping[str, Any]) -> Usage:
        if fmt is Format.ANTHROPIC:
            return Usage(
                input=_int(raw.get("input_tokens")),
                cache_write=_int(raw.get("cache_creation_input_tokens")),
                cache_hit=_int(raw.get("cache_read_input_tokens")),
                output=_int(raw.get("output_tokens")),
            )
        if fmt is Format.OPENAI:
            prompt = _int(raw.get("prompt_tokens")) or _int(raw.get("total_tokens"))
            cached = _int((raw.get("prompt_tokens_details") or {}).get("cached_tokens"))
            return Usage(
                input=max(prompt - cached, 0),
                cache_hit=cached,
                output=_int(raw.get("completion_tokens")),
            )
        prompt = _int(raw.get("promptTokenCount"))
        cached = _int(raw.get("cachedContentTokenCount"))
        return Usage(
            input=max(prompt - cached, 0),
            cache_hit=cached,
            output=_int(raw.get("candidatesTokenCount")) + _int(raw.get("thoughtsTokenCount")),
        )

    def reasoning(self, delta: Mapping[str, Any]) -> str | None:
        value = delta.get("reasoning_content")
        if value is None:
            value = delta.get("reasoning")
        return value if isinstance(value, str) else None

    def classify(
        self,
        status: int | None,
        headers: Mapping[str, str],
        body: bytes | Mapping[str, Any] | None,
    ) -> UpstreamFailure:
        kind, code, message = error_fields(body)
        text = f"{status or ''} {kind or code}: {message}".strip(" :")
        failure = self._kind(status, kind.lower(), code.lower())
        if failure is FailureKind.BAD_REQUEST and _context_exceeded(kind, code, message):
            failure = FailureKind.CONTEXT_LENGTH_EXCEEDED
        rejected = failure in (FailureKind.BAD_REQUEST, FailureKind.CONTEXT_LENGTH_EXCEEDED)
        return UpstreamFailure(
            kind=failure,
            message=text or t("call.upstreamError"),
            status=status,
            retry_after_s=_retry_after(headers),
            body=body if rejected and isinstance(body, bytes) else None,
        )

    def _kind(self, status: int | None, kind: str, code: str) -> FailureKind:
        hint = f"{kind} {code}"
        if "billing" in hint or "insufficient_balance" in hint:
            return FailureKind.NO_BALANCE
        if status is None:
            if "rate_limit" in hint:
                return FailureKind.RATE_LIMITED
            if "authentication" in hint:
                return FailureKind.AUTH_FAILED
            if "invalid_request" in hint:
                return FailureKind.BAD_REQUEST
            return FailureKind.OVERLOADED
        if status in (400, 413, 422):
            return FailureKind.BAD_REQUEST
        if status == 401:
            return FailureKind.AUTH_FAILED
        if status == 402:
            return FailureKind.NO_BALANCE
        if status == 429:
            return FailureKind.RATE_LIMITED
        return FailureKind.OVERLOADED

    async def balance(self, account: AccountRef, client: httpx.AsyncClient) -> Decimal | None:
        if not (self.spec.balance_url and self.spec.balance_path):
            return None
        secret = await account.secret.reveal()
        resp = await client.get(self.spec.balance_url, headers=self.auth(Format.OPENAI, secret))
        resp.raise_for_status()
        value = _dig(resp.json(), self.spec.balance_path)
        try:
            return Decimal(str(value))
        except (InvalidOperation, ValueError):
            return None

    async def list_models(self, account: AccountRef, client: httpx.AsyncClient) -> list[str] | None:
        if not self.spec.list_models:
            return None
        fmt = next((f for f in self.spec.formats if account.endpoints.get(f)), None)
        if fmt is None:
            return None
        secret = await account.secret.reveal()
        resp = await client.get(
            self.url(fmt, account.endpoints[fmt], Op.MODELS), headers=self.auth(fmt, secret)
        )
        resp.raise_for_status()
        data = resp.json()
        if fmt is Format.GOOGLE:
            return [str(m.get("name", "")).removeprefix("models/") for m in data.get("models", [])]
        return [str(m.get("id")) for m in data.get("data", []) if m.get("id")]
