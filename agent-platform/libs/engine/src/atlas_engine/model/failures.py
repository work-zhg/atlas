from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import uuid4

from atlas_engine.contracts.errors import (
    CONTEXT_TOO_LONG,
    MODEL_BUSY,
    ContextOverflow,
    EngineError,
    ModelBadRequest,
    ModelBeyondAbility,
    ModelInterrupted,
    ModelNotAllowed,
    ModelRateLimited,
    ModelUnavailable,
    UnsupportedProtocol,
)
from atlas_engine.i18n import t

__all__ = ["BAD_FORMAT", "INTERRUPTED", "NO_ANSWER", "ModelFailure"]

logger = logging.getLogger(__name__)

INTERRUPTED = "interrupted"
BAD_FORMAT = "bad_format"
NO_ANSWER = "no_answer"
_BAD_REQUEST = "bad_request"


@dataclass(frozen=True)
class _Action:
    error: type[EngineError]
    message: str
    again: bool = False
    tell_admin: bool = False


_ACTIONS: dict[str, _Action] = {
    "model_busy": _Action(ModelRateLimited, MODEL_BUSY, again=True),
    "upstream_error": _Action(ModelUnavailable, MODEL_BUSY, again=True),
    "upstream_timeout": _Action(ModelUnavailable, MODEL_BUSY, again=True),
    NO_ANSWER: _Action(ModelUnavailable, MODEL_BUSY, again=True),
    INTERRUPTED: _Action(ModelInterrupted, t("model.cutOff"), again=True),
    BAD_FORMAT: _Action(ModelInterrupted, t("model.cutOff"), again=True),
    "context_length_exceeded": _Action(ContextOverflow, CONTEXT_TOO_LONG),
    "key_limit": _Action(ModelNotAllowed, t("model.keyLimit")),
    "key_invalid": _Action(ModelUnavailable, t("model.keyReset"), tell_admin=True),
    "model_forbidden": _Action(ModelNotAllowed, t("model.notAssigned"), tell_admin=True),
    "no_route": _Action(ModelUnavailable, t("model.noRoute"), tell_admin=True),
    "beyond_capability": _Action(ModelBeyondAbility, t("model.beyondAbility")),
    "format_unsupported": _Action(UnsupportedProtocol, t("model.protocolUnsupported")),
}

_RATE_LIMITED = 429


class ModelFailure(Exception):
    def __init__(
        self,
        category: str,
        *,
        status: int | None = None,
        detail: str = "",
        retry_after_s: float | None = None,
        give_up: bool = False,
    ) -> None:
        super().__init__(f"{category}（{status or '-'}）：{detail[:2000]}")
        self.category = category
        self.status = status
        self.retry_after_s = retry_after_s
        self._give_up = give_up

    @classmethod
    def of_status(cls, status: int, **about: object) -> ModelFailure:
        if status == _RATE_LIMITED:
            category = "model_busy"
        elif status >= 500:
            category = "upstream_error"
        else:
            category = _BAD_REQUEST
        return cls(category, status=status, **about)  # type: ignore[arg-type]

    @property
    def again(self) -> bool:
        action = _ACTIONS.get(self.category)
        return action is not None and action.again and not self._give_up

    @property
    def overflow(self) -> bool:
        return self.category == "context_length_exceeded"

    def explain(self, model: str) -> EngineError:
        action = _ACTIONS.get(self.category)
        if action is None:
            error_id = uuid4().hex[:12]
            logger.error("问模型 %s 的请求有误，编号 %s：%s", model, error_id, self)
            return ModelBadRequest(
                t("model.badRequest", error_id=error_id),
                error_id=error_id,
                status_code=self.status,
                reason=self.category,
            )
        log = logger.error if action.tell_admin else logger.warning
        log("问模型 %s 没成：%s", model, self)
        return action.error(action.message, status_code=self.status, reason=self.category)
