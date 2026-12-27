from __future__ import annotations

from collections.abc import Mapping

SYSTEM_BUSY = "系统忙不过来了，请稍后再试"
MODEL_QUOTA = "当前模型的额度用完了（或请求太频繁），可以换一个模型，或稍后再试"
MODEL_NO_ROUTE = "这个模型暂时用不了，可以换一个模型，或者联系模型管理员"
MODEL_BUSY = "当前模型正忙（请求太多），请稍等一会儿再试，或者换一个模型"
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
    kind = "model_empty_response"
    retryable = True


class ModelOutputTruncated(EngineError):
    kind = "model_output_truncated"


class ContextOverflow(EngineError):
    kind = "context_overflow"


class LimitExceeded(EngineError):
    kind = "limit_exceeded"


class ModelRefused(EngineError):
    kind = "model_refused"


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
    status = getattr(exc, "status_code", None)
    if isinstance(status, int) and status >= 400:
        return status
    body = getattr(exc, "body", None)
    error = body.get("error") if isinstance(body, Mapping) else None
    if isinstance(error, Mapping):
        return _ERROR_TYPE_STATUS.get(str(error.get("type")))
    return None


def error_category(exc: BaseException) -> str | None:
    body = getattr(exc, "body", None)
    error = body.get("error", body) if isinstance(body, Mapping) else None
    category = error.get("category") if isinstance(error, Mapping) else None
    return str(category) if category else None


_CONTEXT_LENGTH_EXCEEDED = "context_length_exceeded"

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
    if category := error_category(exc):
        return category == _CONTEXT_LENGTH_EXCEEDED
    status = _status_of(exc)
    if status is not None and (status == 429 or not 400 <= status < 500):
        return False
    text = str(exc).lower()
    return any(hint in text for hint in _OVERFLOW_HINTS)


def classify(exc: BaseException) -> EngineError:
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


REFUSAL_STOP_REASONS = frozenset({"refusal"})
