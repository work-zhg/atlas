from __future__ import annotations

from atlas_base import SYSTEM_BUSY

from ..i18n import t

MODEL_BUSY = t("model.busy")
CONTEXT_TOO_LONG = t("model.contextTooLong")


class EngineError(Exception):
    kind: str = "engine_error"
    retryable: bool = False

    def __init__(self, message: str, **details: object) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class InvalidSpec(EngineError):
    kind = "invalid_spec"


class UnsupportedProtocol(EngineError):
    kind = "unsupported_protocol"


class ModelRateLimited(EngineError):
    kind = "model_rate_limited"
    retryable = True


class ModelUnavailable(EngineError):
    kind = "model_unavailable"
    retryable = True


class ModelInterrupted(EngineError):
    kind = "model_interrupted"
    retryable = True


class ModelNotAllowed(EngineError):
    kind = "model_not_allowed"


class ModelBeyondAbility(EngineError):
    kind = "model_beyond_ability"


class ModelBadRequest(EngineError):
    kind = "model_bad_request"


class ModelEmptyResponse(EngineError):
    kind = "model_empty_response"
    retryable = True


class ModelOutputTruncated(EngineError):
    kind = "model_output_truncated"


class ContextOverflow(EngineError):
    kind = "context_overflow"


class LimitExceeded(EngineError):
    kind = "limit_exceeded"


class RunStuck(EngineError):
    kind = "run_stuck"


class ModelRefused(EngineError):
    kind = "model_refused"


class InternalFailure(EngineError):
    kind = "internal_error"
    retryable = True

    def __init__(self, error_id: str) -> None:
        super().__init__(SYSTEM_BUSY, error_id=error_id)
