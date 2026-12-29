from __future__ import annotations

from atlas_engine.contracts import (
    MODEL_BUSY,
    MODEL_NO_ROUTE,
    EngineError,
    ModelRateLimited,
    ModelUnavailable,
    error_category,
)
from atlas_engine.i18n import t

__all__ = ["GatewayFailureExplainer", "ModelCallRefused"]


class ModelCallRefused(EngineError):
    kind = "model_not_allowed"


class GatewayFailureExplainer:
    @staticmethod
    def explain(exc: BaseException) -> EngineError | None:
        status = getattr(exc, "status_code", None)
        category = error_category(exc)
        if category == "key_invalid":
            return ModelUnavailable(
                t("model.keyReset"),
                status_code=status,
                reason=category,
            )
        if category == "model_forbidden":
            return ModelCallRefused(
                t("model.notAssigned"),
                status_code=status,
                reason=category,
            )
        if category == "key_limit":
            return ModelCallRefused(
                t("model.keyLimit"),
                status_code=status,
                reason=category,
            )
        if category == "no_route":
            return ModelUnavailable(MODEL_NO_ROUTE, status_code=status, reason=category)
        if category == "model_busy":
            return ModelRateLimited(MODEL_BUSY, status_code=status, reason=category)
        return None
