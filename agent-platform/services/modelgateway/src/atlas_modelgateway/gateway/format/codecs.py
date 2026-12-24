"""读写器：每种入口格式一个，只读写少数字段，不做整体转换。

    summarize   读出共同信息（模型名、会话标识、参数、有没有图片/文档/工具、大致长度）
    strip       去掉请求里的参数字段（思考、力度、温度……和 params）：参数由写法按上游格式另写
    apply       按 ParamPlan 在原格式上改模型名、最大输出、历史里的思考块
    outgoing    回答写回调用方前的小改动：模型名换回调用时的名字、思考块（含加密思考块）打来源标记
    inspect     看一段回答：是不是内容、带没带用量、是不是错误
    error_*     把网关的错误写成这种格式

★ 只按入口格式读：转换过的回答已经是入口格式。
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from ...shared.kernel import (
    ErrorCategory,
    GatewayError,
    Interface,
    ParamPlan,
    RequestSummary,
)
from .sse import SSEEvent

__all__ = [
    "SESSION_HEADER",
    "STAMP_PREFIX",
    "AnthropicCodec",
    "FormatCodec",
    "OpenAICodec",
    "OutContext",
    "Peek",
    "unwrap_signature",
    "wrap_signature",
]

#: 会话标识请求头：同一会话落在同一条线路上（不带时个人 Key 按 Key 粘连，客户端 Key 加权随机）
SESSION_HEADER = "x-session-id"
#: 思考块签名与加密思考块前的来源标记：atlas1:<来源>:<原文>
STAMP_PREFIX = "atlas1:"
#: 估算 token：几个字符算一个。★ 英文和中文分开：统一按 3 个字符算，中文会少算一半以上，用估算值决定
#: 何时压缩的调用方（count_tokens）就压得太晚。取中间值：上下文检查靠它拦截，宁可放过不误拒
_ASCII_CHARS_PER_TOKEN = 3
_WIDE_CHARS_PER_TOKEN = 1.5


def wrap_signature(stamp: str, original: str) -> str:
    return f"{STAMP_PREFIX}{stamp}:{original}" if stamp else original


def unwrap_signature(signature: str) -> tuple[str | None, str]:
    """→ (来源标记, 原签名)；没有标记的是 (None, 原样)。"""
    if not signature.startswith(STAMP_PREFIX):
        return None, signature
    stamp, _, original = signature[len(STAMP_PREFIX) :].partition(":")
    return stamp, original


@dataclass(frozen=True)
class OutContext:
    #: 调用时的模型名（上游模型名要换回它）
    model: str
    stamp: str = ""
    #: OpenAI 格式：调用方自己要了流式用量
    caller_wants_usage: bool = True


@dataclass(frozen=True)
class Peek:
    """一段回答的要点（入口格式）。"""

    is_content: bool = False
    usage: Mapping[str, Any] | None = None
    error: Mapping[str, Any] | None = None
    stop_reason: str | None = None
    #: 这一段不转给调用方（OpenAI 格式里调用方没要的用量段）
    drop: bool = False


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
    """估算 token：只数文字，跳过图片、二进制文件的 base64（纯文本 document 块照数）。"""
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


def _session(headers: Mapping[str, str], fallback: Any) -> str | None:
    lower = {k.lower(): v for k, v in headers.items()}
    value = lower.get(SESSION_HEADER) or fallback
    return str(value) if value else None


#: 请求体里按 key-value 传的模型参数（通用 key 和模型登记的定制 key）：比标准协议字段优先
PARAMS_FIELD = "params"


def _with_params(standard: Mapping[str, Any], body: Mapping[str, Any]) -> dict[str, Any]:
    """标准协议字段读成的通用 key，再用请求体里的 params 覆盖；值为 None 的当没说。"""
    out = {k: v for k, v in standard.items() if v is not None}
    extra = body.get(PARAMS_FIELD)
    if isinstance(extra, Mapping):
        out.update({str(k): v for k, v in extra.items() if v is not None})
    return out


# ════════════════════════════════════════════════════════════════════════
# Anthropic 格式
# ════════════════════════════════════════════════════════════════════════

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


#: Anthropic 的 thinking.type → 通用 key thinking 的取值
_ANTHROPIC_THINKING = {"adaptive": "adaptive", "enabled": "budget", "disabled": "off"}
#: Anthropic 格式里属于参数的字段（output_config 里只有 effort 是参数）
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
        """历史里的思考块与加密思考块：同一上游模型产生的还原后带回，换了上游产生的去掉。"""
        result: list[Any] = []
        for message in messages:
            content = message.get("content") if isinstance(message, Mapping) else None
            if not isinstance(content, list) or not any(
                isinstance(b, Mapping) and b.get("type") in ("thinking", "redacted_thinking")
                for b in content
            ):
                result.append(message)
                continue
            # 同条消息里若已经有别家来源标记，未打标的加密思考块也一并剥离，避免发给新上游触发 400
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
                        continue  # 转换来的思考（上游没有签名）带不回去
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
                return Peek(is_content=True)
            case "content_block_start":
                block = (event.json().get("content_block") or {}).get("type")
                return Peek(is_content=block in _CONTENT_BLOCKS)
            case "message_start":
                return Peek(usage=(event.json().get("message") or {}).get("usage"))
            case "message_delta":
                data = event.json()
                return Peek(
                    usage=data.get("usage"),
                    stop_reason=(data.get("delta") or {}).get("stop_reason"),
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
                "message": err.message,
                # 调用方按类别给提示（Key 限额用完换模型没用，模型繁忙换模型有用）
                "category": err.category.value,
            },
        }

    def error_event(self, err: GatewayError) -> SSEEvent:
        return SSEEvent.of(self.error_body(err), "error")


# ════════════════════════════════════════════════════════════════════════
# OpenAI 格式（Chat Completions）
# ════════════════════════════════════════════════════════════════════════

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


#: OpenAI 格式里属于参数的字段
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
        # reasoning_effort 的 none / minimal 是「不思考」，别的是力度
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
            # 用量只在最后一段给，有的供应商默认不给：要求它带上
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
        content = any(
            (c.get("delta") or {}).get(k)
            for c in choices
            for k in ("content", "tool_calls", "reasoning_content", "reasoning", "refusal")
        )
        stop = next((c.get("finish_reason") for c in choices if c.get("finish_reason")), None)
        usage = data.get("usage")
        return Peek(
            is_content=bool(content),
            usage=usage,
            stop_reason=stop,
            drop=bool(usage) and not choices and not ctx.caller_wants_usage,
        )

    def body_usage(self, data: Mapping[str, Any]) -> Mapping[str, Any] | None:
        return data.get("usage")

    def error_body(self, err: GatewayError) -> dict[str, Any]:
        return {
            "error": {
                "message": err.message,
                "type": _OPENAI_ERROR_TYPE[err.category],
                "code": err.category.value,
            }
        }

    def error_event(self, err: GatewayError) -> SSEEvent:
        return SSEEvent.of(self.error_body(err))


def deep_copy(body: Mapping[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(dict(body))
