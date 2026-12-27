from __future__ import annotations

from atlas_engine.contracts import (
    MODEL_BUSY,
    MODEL_NO_ROUTE,
    EngineError,
    ModelRateLimited,
    ModelUnavailable,
    error_category,
)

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
                "模型 Key 在本轮进行中被重置或停用，本轮已停止：重发即可换用新的 Key；"
                "如果 Key 已被停用，请联系模型管理员",
                status_code=status,
                reason=category,
            )
        if category == "model_forbidden":
            return ModelCallRefused(
                "本轮已停止：这个模型已经不在智能体的模型 Key 里，请联系模型管理员重新分配",
                status_code=status,
                reason=category,
            )
        if category == "key_limit":
            return ModelCallRefused(
                "本轮已停止：智能体的模型 Key 到了限额（预算或每分钟次数），请联系模型管理员",
                status_code=status,
                reason=category,
            )
        if category == "no_route":
            return ModelUnavailable(MODEL_NO_ROUTE, status_code=status, reason=category)
        if category == "model_busy":
            return ModelRateLimited(MODEL_BUSY, status_code=status, reason=category)
        return None
