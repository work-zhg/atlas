from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from atlas_base import localize
from atlas_base.sse import SSEEvent

from ...shared.kernel import (
    ErrorCategory,
    GatewayError,
    Interface,
    ParamPlan,
    RequestSummary,
)

__all__ = [
    "SESSION_HEADER",
    "STAMP_PREFIX",
    "AnthropicCodec",
    "FormatCodec",
    "OpenAICodec",
    "OutContext",
    "Peek",
    "carry_input_usage",
    "unwrap_signature",
    "wrap_signature",
]

SESSION_HEADER = "x-session-id"
STAMP_PREFIX = "atlas1:"
_ASCII_CHARS_PER_TOKEN = 3
_WIDE_CHARS_PER_TOKEN = 1.5


def wrap_signature(stamp: str, original: str) -> str:
    return f"{STAMP_PREFIX}{stamp}:{original}" if stamp else original


def unwrap_signature(signature: str) -> tuple[str | None, str]:
    if not signature.startswith(STAMP_PREFIX):
        return None, signature
    stamp, _, original = signature[len(STAMP_PREFIX) :].partition(":")
    return stamp, original


@dataclass(frozen=True)
class OutContext:
    model: str
    stamp: str = ""
    caller_wants_usage: bool = True


@dataclass(frozen=True)
class Peek:
    is_content: bool = False
    usage: Mapping[str, Any] | None = None
    error: Mapping[str, Any] | None = None
    stop_reason: str | None = None
    drop: bool = False
    output_tokens: float = 0
    thinking_dropped: tuple[str, ...] = ()


class FormatCodec(Protocol):
    def summarize(
        self, body: Mapping[str, Any], headers: Mapping[str, str], interface: Interface
    ) -> RequestSummary: ...

    def strip(self, body: Mapping[str, Any]) -> dict[str, Any]: ...

    def apply(self, body: Mapping[str, Any], plan: ParamPlan) -> dict[str, Any]: ...

    def outgoing(self, event: SSEEvent, ctx: OutContext) -> SSEEvent: ...

    def outgoing_body(self, data: dict[str, Any], ctx: OutContext) -> dict[str, Any]: ...

    def inspect(self, event: SSEEvent, ctx: OutContext) -> Peek: ...

    def body_usage(self, data: Mapping[str, Any]) -> Mapping[str, Any] | None: ...

    def error_body(self, err: GatewayError) -> dict[str, Any]: ...

    def error_event(self, err: GatewayError) -> SSEEvent: ...


def _is_binary_document(block: Mapping[str, Any]) -> bool:
    source = block.get("source")
    return not (isinstance(source, Mapping) and source.get("type") == "text")


def _text_tokens(value: Any) -> float:
    if isinstance(value, str):
        narrow = len(value) if value.isascii() else len(value.encode("ascii", "ignore"))
        return narrow / _ASCII_CHARS_PER_TOKEN + (len(value) - narrow) / _WIDE_CHARS_PER_TOKEN
    if isinstance(value, list):
        return sum(_text_tokens(v) for v in value)
    if isinstance(value, Mapping):
        if value.get("type") == "text" and isinstance(value.get("data"), str):
            return _text_tokens(value["data"])
        if value.get("type") in ("base64", "redacted_thinking") or (
            "data" in value and value.get("type") == "base64"
        ):
            return 0
        return sum(
            _text_tokens(v) for k, v in value.items() if k not in ("data", "url", "image_url")
        )
    return 0


_ANTHROPIC_OUTPUT_KEYS = ("text", "thinking", "partial_json")
_INPUT_USAGE_KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def _written_tokens(value: Any) -> float:
    if not isinstance(value, list):
        return _text_tokens(value)
    calls = [(c.get("function") or {}) for c in value if isinstance(c, Mapping)]
    return sum(_text_tokens(f.get("name")) + _text_tokens(f.get("arguments")) for f in calls)


def carry_input_usage(event: SSEEvent, started: Mapping[str, Any] | None) -> SSEEvent:
    if event.event != "message_delta" or not started:
        return event
    data = event.json()
    usage = data.get("usage") or {}
    missing = {k: started[k] for k in _INPUT_USAGE_KEYS if started.get(k) and not usage.get(k)}
    if not missing:
        return event
    return SSEEvent.of({**data, "usage": {**usage, **missing}}, event.event)


def dropped_thinking(data: Mapping[str, Any]) -> tuple[str, ...]:
    done = data.get("input_transformations")
    return tuple(
        str(item.get("reason") or "unknown")
        for item in (done if isinstance(done, list) else [])
        if isinstance(item, Mapping) and item.get("type") == "thinking_dropped"
    )


def _session(headers: Mapping[str, str], fallback: Any) -> str | None:
    lower = {k.lower(): v for k, v in headers.items()}
    value = lower.get(SESSION_HEADER) or fallback
    return str(value) if value else None


PARAMS_FIELD = "params"


def _with_params(standard: Mapping[str, Any], body: Mapping[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in standard.items() if v is not None}
    extra = body.get(PARAMS_FIELD)
    if isinstance(extra, Mapping):
        out.update({str(k): v for k, v in extra.items() if v is not None})
    return out


_ANTHROPIC_ERROR_TYPE = {
    ErrorCategory.KEY_INVALID: "authentication_error",
    ErrorCategory.MODEL_FORBIDDEN: "permission_error",
    ErrorCategory.BEYOND_CAPABILITY: "invalid_request_error",
    ErrorCategory.FORMAT_UNSUPPORTED: "invalid_request_error",
    ErrorCategory.BAD_REQUEST: "invalid_request_error",
    ErrorCategory.CONTEXT_LENGTH_EXCEEDED: "invalid_request_error",
    ErrorCategory.KEY_LIMIT: "rate_limit_error",
    ErrorCategory.MODEL_BUSY: "rate_limit_error",
    ErrorCategory.NO_ROUTE: "overloaded_error",
    ErrorCategory.UPSTREAM_ERROR: "api_error",
    ErrorCategory.UPSTREAM_TIMEOUT: "api_error",
    ErrorCategory.INTERRUPTED: "api_error",
}

_CONTENT_BLOCKS = ("text", "thinking", "redacted_thinking", "tool_use", "server_tool_use")


_ANTHROPIC_THINKING = {"adaptive": "adaptive", "enabled": "budget", "disabled": "off"}
_ANTHROPIC_PARAM_FIELDS = ("thinking", "temperature", "top_p", "top_k", PARAMS_FIELD)


class AnthropicCodec:
    def summarize(
        self, body: Mapping[str, Any], headers: Mapping[str, str], interface: Interface
    ) -> RequestSummary:
        thinking = body.get("thinking")
        thinking = thinking if isinstance(thinking, Mapping) else {}
        output_config = body.get("output_config")
        output_config = output_config if isinstance(output_config, Mapping) else {}
        params = _with_params(
            {
                "thinking": _ANTHROPIC_THINKING.get(str(thinking.get("type"))),
                "thinking_budget": thinking.get("budget_tokens"),
                "thinking_display": thinking.get("display"),
                "effort": output_config.get("effort"),
                "temperature": body.get("temperature"),
                "top_p": body.get("top_p"),
                "top_k": body.get("top_k"),
            },
            body,
        )
        has_images, has_documents, stamps = False, False, set()
        for message in body.get("messages") or []:
            content = message.get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, Mapping):
                    continue
                kind_ = block.get("type")
                if kind_ == "image":
                    has_images = True
                elif kind_ == "document" and _is_binary_document(block):
                    has_documents = True
                elif kind_ == "tool_result" and isinstance(block.get("content"), list):
                    for inner in block["content"]:
                        if not isinstance(inner, Mapping):
                            continue
                        if inner.get("type") == "image":
                            has_images = True
                        elif inner.get("type") == "document" and _is_binary_document(inner):
                            has_documents = True
                elif kind_ == "thinking":
                    stamp, _ = unwrap_signature(str(block.get("signature") or ""))
                    if stamp:
                        stamps.add(stamp)
                elif kind_ == "redacted_thinking":
                    stamp, _ = unwrap_signature(str(block.get("data") or ""))
                    if stamp:
                        stamps.add(stamp)
        tokens = (
            _text_tokens(body.get("system"))
            + _text_tokens(body.get("messages"))
            + _text_tokens(body.get("tools"))
        )
        return RequestSummary(
            model=str(body.get("model") or ""),
            interface=interface,
            stream=bool(body.get("stream")),
            session_key=_session(headers, (body.get("metadata") or {}).get("user_id")),
            params=params,
            max_output=body.get("max_tokens"),
            has_images=has_images,
            has_documents=has_documents,
            has_tools=bool(body.get("tools")),
            approx_input_tokens=int(tokens),
            thinking_stamps=frozenset(stamps),
        )

    def strip(self, body: Mapping[str, Any]) -> dict[str, Any]:
        out = {k: v for k, v in body.items() if k not in _ANTHROPIC_PARAM_FIELDS}
        config = out.get("output_config")
        if isinstance(config, Mapping):
            rest = {k: v for k, v in config.items() if k != "effort"}
            if rest:
                out["output_config"] = rest
            else:
                out.pop("output_config")
        return out

    def apply(self, body: Mapping[str, Any], plan: ParamPlan) -> dict[str, Any]:
        out = dict(body)
        out["model"] = plan.upstream_model
        if plan.max_output is not None:
            out["max_tokens"] = plan.max_output
        if "messages" in out:
            out["messages"] = self._history(out["messages"], plan)
        return out

    @staticmethod
    def _history(messages: list[Any], plan: ParamPlan) -> list[Any]:
        result: list[Any] = []
        for message in messages:
            content = message.get("content") if isinstance(message, Mapping) else None
            if not isinstance(content, list) or not any(
                isinstance(b, Mapping) and b.get("type") in ("thinking", "redacted_thinking")
                for b in content
            ):
                result.append(message)
                continue
            msg_stamps = {
                s
                for b in content
                if isinstance(b, Mapping) and b.get("type") in ("thinking", "redacted_thinking")
                for s in [
                    unwrap_signature(
                        str(b.get("signature" if b.get("type") == "thinking" else "data") or "")
                    )[0]
                ]
                if s is not None
            }
            foreign_msg = bool(msg_stamps) and plan.stamp not in msg_stamps
            blocks = []
            for block in content:
                kind = block.get("type") if isinstance(block, Mapping) else None
                if kind == "thinking":
                    stamp, original = unwrap_signature(str(block.get("signature") or ""))
                    if plan.strip_history_thinking or (stamp is not None and stamp != plan.stamp):
                        continue
                    if stamp is not None and not original:
                        continue
                    blocks.append({**block, "signature": original})
                elif kind == "redacted_thinking":
                    stamp, original = unwrap_signature(str(block.get("data") or ""))
                    if plan.strip_history_thinking:
                        continue
                    if stamp is not None:
                        if stamp != plan.stamp or not original:
                            continue
                        blocks.append({**block, "data": original})
                    elif not foreign_msg:
                        blocks.append(block)
                else:
                    blocks.append(block)
            result.append({**message, "content": blocks or [{"type": "text", "text": ""}]})
        return result

    def outgoing(self, event: SSEEvent, ctx: OutContext) -> SSEEvent:
        name = event.event
        if name == "message_start":
            data = event.json()
            message = dict(data.get("message") or {})
            message["model"] = ctx.model
            return SSEEvent.of({**data, "message": message}, name)
        if name == "content_block_start" and ctx.stamp and '"redacted_thinking"' in event.data:
            data = event.json()
            cb = dict(data.get("content_block") or {})
            if cb.get("type") == "redacted_thinking":
                cb["data"] = wrap_signature(ctx.stamp, str(cb.get("data") or ""))
                return SSEEvent.of({**data, "content_block": cb}, name)
        if name == "content_block_delta" and ctx.stamp and '"signature_delta"' in event.data:
            data = event.json()
            delta = dict(data.get("delta") or {})
            delta["signature"] = wrap_signature(ctx.stamp, str(delta.get("signature") or ""))
            return SSEEvent.of({**data, "delta": delta}, name)
        return event

    def outgoing_body(self, data: dict[str, Any], ctx: OutContext) -> dict[str, Any]:
        out = {**data, "model": ctx.model}
        if ctx.stamp and isinstance(data.get("content"), list):
            blocks = []
            for b in data["content"]:
                if isinstance(b, Mapping) and b.get("type") == "thinking":
                    blocks.append(
                        {**b, "signature": wrap_signature(ctx.stamp, str(b.get("signature") or ""))}
                    )
                elif isinstance(b, Mapping) and b.get("type") == "redacted_thinking":
                    blocks.append(
                        {**b, "data": wrap_signature(ctx.stamp, str(b.get("data") or ""))}
                    )
                else:
                    blocks.append(b)
            out["content"] = blocks
        return out

    def inspect(self, event: SSEEvent, ctx: OutContext) -> Peek:
        match event.event:
            case "content_block_delta":
                delta = event.json().get("delta") or {}
                return Peek(
                    is_content=True,
                    output_tokens=sum(_text_tokens(delta.get(k)) for k in _ANTHROPIC_OUTPUT_KEYS),
                )
            case "content_block_start":
                block = (event.json().get("content_block") or {}).get("type")
                return Peek(is_content=block in _CONTENT_BLOCKS)
            case "message_start":
                message = event.json().get("message") or {}
                return Peek(usage=message.get("usage"), thinking_dropped=dropped_thinking(message))
            case "message_delta":
                data = event.json()
                return Peek(
                    usage=data.get("usage"),
                    stop_reason=(data.get("delta") or {}).get("stop_reason"),
                    thinking_dropped=dropped_thinking(data),
                )
            case "error":
                return Peek(error=event.json())
            case _:
                return Peek()

    def body_usage(self, data: Mapping[str, Any]) -> Mapping[str, Any] | None:
        return data.get("usage")

    def error_body(self, err: GatewayError) -> dict[str, Any]:
        return {
            "type": "error",
            "error": {
                "type": _ANTHROPIC_ERROR_TYPE[err.category],
                "message": localize(err.message),
                "category": err.category.value,
            },
        }

    def error_event(self, err: GatewayError) -> SSEEvent:
        return SSEEvent.of(self.error_body(err), "error")


_OPENAI_ERROR_TYPE = {
    ErrorCategory.KEY_INVALID: "authentication_error",
    ErrorCategory.MODEL_FORBIDDEN: "permission_error",
    ErrorCategory.BEYOND_CAPABILITY: "invalid_request_error",
    ErrorCategory.FORMAT_UNSUPPORTED: "invalid_request_error",
    ErrorCategory.BAD_REQUEST: "invalid_request_error",
    ErrorCategory.CONTEXT_LENGTH_EXCEEDED: "invalid_request_error",
    ErrorCategory.KEY_LIMIT: "rate_limit_error",
    ErrorCategory.MODEL_BUSY: "rate_limit_error",
    ErrorCategory.NO_ROUTE: "service_unavailable",
    ErrorCategory.UPSTREAM_ERROR: "server_error",
    ErrorCategory.UPSTREAM_TIMEOUT: "server_error",
    ErrorCategory.INTERRUPTED: "server_error",
}


_OPENAI_PARAM_FIELDS = ("reasoning_effort", "temperature", "top_p", "top_k", PARAMS_FIELD)


class OpenAICodec:
    def summarize(
        self, body: Mapping[str, Any], headers: Mapping[str, str], interface: Interface
    ) -> RequestSummary:
        effort = body.get("reasoning_effort")
        has_images = False
        has_documents = False
        for message in body.get("messages") or []:
            content = message.get("content") if isinstance(message, Mapping) else None
            if isinstance(content, list):
                for p in content:
                    if not isinstance(p, Mapping):
                        continue
                    if p.get("type") in ("image_url", "input_image"):
                        has_images = True
                    elif p.get("type") == "file":
                        has_documents = True
        tokens = (
            _text_tokens(body.get("messages"))
            + _text_tokens(body.get("tools"))
            + _text_tokens(body.get("input"))
        )
        no_thinking = effort in ("none", "minimal")
        params = _with_params(
            {
                "thinking": "off" if no_thinking else None,
                "effort": None if no_thinking else effort,
                "temperature": body.get("temperature"),
                "top_p": body.get("top_p"),
                "top_k": body.get("top_k"),
            },
            body,
        )
        return RequestSummary(
            model=str(body.get("model") or ""),
            interface=interface,
            stream=bool(body.get("stream")),
            session_key=_session(headers, body.get("user")),
            params=params,
            max_output=body.get("max_completion_tokens") or body.get("max_tokens"),
            has_images=has_images,
            has_documents=has_documents,
            has_tools=bool(body.get("tools") or body.get("functions")),
            approx_input_tokens=int(tokens),
        )

    def strip(self, body: Mapping[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in body.items() if k not in _OPENAI_PARAM_FIELDS}

    def apply(self, body: Mapping[str, Any], plan: ParamPlan) -> dict[str, Any]:
        out = dict(body)
        out["model"] = plan.upstream_model
        if plan.max_output is not None:
            key = "max_completion_tokens" if "max_completion_tokens" in out else "max_tokens"
            out[key] = plan.max_output
        if out.get("stream"):
            out["stream_options"] = {**(out.get("stream_options") or {}), "include_usage": True}
        return out

    def outgoing(self, event: SSEEvent, ctx: OutContext) -> SSEEvent:
        if event.done:
            return event
        data = event.json()
        if isinstance(data, dict) and "model" in data:
            return SSEEvent.of({**data, "model": ctx.model}, event.event)
        return event

    def outgoing_body(self, data: dict[str, Any], ctx: OutContext) -> dict[str, Any]:
        return {**data, "model": ctx.model} if "model" in data else data

    def inspect(self, event: SSEEvent, ctx: OutContext) -> Peek:
        if event.done:
            return Peek()
        data = event.json()
        if not isinstance(data, Mapping):
            return Peek()
        if "error" in data:
            return Peek(error=data)
        choices = data.get("choices") or []
        written = [
            value
            for c in choices
            for k in ("content", "tool_calls", "reasoning_content", "reasoning", "refusal")
            if (value := (c.get("delta") or {}).get(k))
        ]
        stop = next((c.get("finish_reason") for c in choices if c.get("finish_reason")), None)
        usage = data.get("usage")
        return Peek(
            is_content=bool(written),
            usage=usage,
            stop_reason=stop,
            drop=bool(usage) and not choices and not ctx.caller_wants_usage,
            output_tokens=sum(_written_tokens(value) for value in written),
        )

    def body_usage(self, data: Mapping[str, Any]) -> Mapping[str, Any] | None:
        return data.get("usage")

    def error_body(self, err: GatewayError) -> dict[str, Any]:
        return {
            "error": {
                "message": localize(err.message),
                "type": _OPENAI_ERROR_TYPE[err.category],
                "code": err.category.value,
            }
        }

    def error_event(self, err: GatewayError) -> SSEEvent:
        return SSEEvent.of(self.error_body(err))


def deep_copy(body: Mapping[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(dict(body))
