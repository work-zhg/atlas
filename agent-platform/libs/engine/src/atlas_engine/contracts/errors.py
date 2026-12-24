"""错误分类学 —— `kind` 与 `run.error_kind` 一一对应（文档 §13.1）。

★ 住在 contracts：错误种类是**事件契约的一部分**（run.failed 携带
  error_kind，前端按它分流展示），抛出方遍布 kernel 中间件（LimitExceeded /
  ContextOverflow）、spec 校验（InvalidSpec）与 runner ——
  典型的「两边都认、谁都不拥有」。
"""

from __future__ import annotations

from collections.abc import Mapping

#: 用户处理不了的模型故障（5xx、网络、请求被上游拒绝）统一这样说 —— 原因只进日志：
#: 原文对用户没有用，还会露出供应商、网关的细节
SYSTEM_BUSY = "系统忙不过来了，请稍后再试"
#: 额度用完、请求太频繁：换一个模型通常就能接着用。
#: ★ 不说「在输入框旁」：TeamFlow 等嵌入方没有模型选择器
MODEL_QUOTA = "当前模型的额度用完了（或请求太频繁），可以换一个模型，或稍后再试"
#: 模型网关的线路都在限流冷却里（model_busy）：一般过一会儿就好，不是额度用完
MODEL_BUSY = "当前模型正忙（请求太多），请稍等一会儿再试，或者换一个模型"
#: 压缩过仍然装不下（多半是一条消息、一次工具结果本身就太长）：用户能自己处理，说清楚怎么办
CONTEXT_TOO_LONG = (
    "对话内容超过了当前模型能处理的长度，"
    "请缩短这次发送的内容、新开一个对话，或换一个上下文更长的模型"
)


class EngineError(Exception):
    kind: str = "engine_error"
    retryable: bool = False

    def __init__(self, message: str, **details: object) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class InvalidSpec(EngineError):
    """AgentSpec 自身不合法 —— 在发起任何模型调用前抛出。"""

    kind = "invalid_spec"


class UnsupportedProvider(EngineError):
    kind = "unsupported_provider"


class ModelRateLimited(EngineError):
    kind = "model_rate_limited"
    retryable = True


class ModelUnavailable(EngineError):
    kind = "model_unavailable"
    retryable = True


class ModelEmptyResponse(EngineError):
    """模型这一轮什么也没给：没有正文、没有工具调用。

    ★ 不能当成功：用户看到的是「发了消息、没有回复」。常见于 Gemini 把工具调用写坏
      （MALFORMED_FUNCTION_CALL）—— LiteLLM 把它转成了普通的 end_turn，原因到这里已经丢了。
    """

    kind = "model_empty_response"
    retryable = True


class ModelOutputTruncated(EngineError):
    """最后一次回复写到模型的输出上限被截断、没有调工具（调高上限重试过一次仍然如此）。

    ★ 不能当成功：用户看到的是没说完的话；截在思考里时什么都看不到（qwen4 只有 8K 输出）。
    """

    kind = "model_output_truncated"


class ContextOverflow(EngineError):
    """压缩之后仍然超窗口（文档 §7.6）。正常情况用户不该看到。"""

    kind = "context_overflow"


class LimitExceeded(EngineError):
    kind = "limit_exceeded"


class ModelRefused(EngineError):
    """模型拒绝作答（`stop_reason: refusal`）。

    不是故障，重试也没用 —— 原样把模型的说明展示给用户（§13.1）。
    """

    kind = "model_refused"


#: Anthropic 协议的 error.type → HTTP 状态码。流式响应中途出错时 HTTP 已经回了 200，
#: 原因只在 SSE error 事件的 error.type 里（LiteLLM 的 mid-stream error 就是这样）
_ERROR_TYPE_STATUS = {
    "invalid_request_error": 400,
    "authentication_error": 401,
    "permission_error": 403,
    "not_found_error": 404,
    "request_too_large": 413,
    "rate_limit_error": 429,
    "api_error": 500,
    "overloaded_error": 529,
}


def _status_of(exc: BaseException) -> int | None:
    """异常对应的 HTTP 状态：先看异常上的 status_code，不是错误码时看错误体的 error.type。"""
    status = getattr(exc, "status_code", None)
    if isinstance(status, int) and status >= 400:
        return status
    body = getattr(exc, "body", None)
    error = body.get("error") if isinstance(body, Mapping) else None
    if isinstance(error, Mapping):
        return _ERROR_TYPE_STATUS.get(str(error.get("type")))
    return None


def error_category(exc: BaseException) -> str | None:
    """模型网关在错误体里写明的错误类别（error.category）；不是网关给的错误没有。

    Anthropic SDK 的 body 是整个错误体（流式中途出错时是 error 事件的数据），OpenAI SDK 已经取出了
    error 这一层。
    """
    body = getattr(exc, "body", None)
    error = body.get("error", body) if isinstance(body, Mapping) else None
    category = error.get("category") if isinstance(error, Mapping) else None
    return str(category) if category else None


#: 模型网关给「输入超过上下文长度」的错误类别
_CONTEXT_LENGTH_EXCEEDED = "context_length_exceeded"

#: 不经模型网关、直接连供应商时没有类别，只能认各家的措辞（llama.cpp 的是最后一条）
_OVERFLOW_HINTS = (
    "prompt is too long",
    "maximum context length",
    "context length",
    "context_length_exceeded",
    "context window",
    "too many tokens",
    "input is too long",
    "reduce the length",
    "available context size",
)


def is_context_overflow(exc: BaseException) -> bool:
    """模型说输入超过了它的上下文长度。先看网关给的类别；没有类别时按措辞认，只认 4xx。

    ★ 429 不算：限流的说明里也会写「too many tokens」（每分钟的 token 数），压缩了没用。
    """
    if category := error_category(exc):
        return category == _CONTEXT_LENGTH_EXCEEDED
    status = _status_of(exc)
    if status is not None and (status == 429 or not 400 <= status < 500):
        return False
    text = str(exc).lower()
    return any(hint in text for hint in _OVERFLOW_HINTS)


def classify(exc: BaseException) -> EngineError:
    """把上游异常映射到 §13.1 的分类。

    ★ 依据是状态码（实测 anthropic SDK 的异常都带它）与协议里的 error.type，
      不是类名匹配 —— 类名会随 SDK 版本变，这两样是协议的一部分。

    ★ 给用户的说法只分用户能做什么：额度用完 / 太频繁（429）可以换模型或稍后再试；内容太长可以
      缩短、新开对话；其余（5xx、4xx、超时、连不上）用户都处理不了，一律 SYSTEM_BUSY。
      原文由调用方记日志。
    """
    if isinstance(exc, EngineError):
        return exc
    status = _status_of(exc)
    if is_context_overflow(exc):
        return ContextOverflow(CONTEXT_TOO_LONG, status_code=status)
    if status == 429:
        return ModelRateLimited(MODEL_QUOTA, status_code=429)
    if status is not None:
        return ModelUnavailable(SYSTEM_BUSY, status_code=status)
    return ModelUnavailable(SYSTEM_BUSY)


#: `stop_reason` 取这些值时视为模型拒答
REFUSAL_STOP_REASONS = frozenset({"refusal"})
