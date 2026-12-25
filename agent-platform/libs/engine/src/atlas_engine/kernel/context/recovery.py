from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from langchain_core.messages import BaseMessage

from atlas_engine.contracts import is_context_overflow
from atlas_engine.kernel.context.compactor import Compactor

__all__ = ["CallRecovery", "is_output_truncated"]


def is_output_truncated(message: BaseMessage) -> bool:
    meta = getattr(message, "response_metadata", None) or {}
    return meta.get("stop_reason") == "max_tokens" or meta.get("finish_reason") == "length"


class CallRecovery:
    def __init__(self, *, compactor: Compactor | None = None, max_output_cap: int | None = None) -> None:
        self._compactor = compactor
        self._max_output_cap = max_output_cap

    async def shrink(
        self,
        error: BaseException,
        messages: list[BaseMessage],
        *,
        tokens: int,
        measure: Callable[[Sequence[BaseMessage]], int],
    ) -> list[BaseMessage] | None:
        if self._compactor is None or not is_context_overflow(error):
            return None
        return await self._compactor.compact(messages, tokens=tokens, reason="overflow", measure=measure)

    def raise_output(self, request: Any, reply: BaseMessage | None) -> dict[str, Any] | None:
        if reply is None or not self._max_output_cap or not is_output_truncated(reply):
            return None
        current = int(
            request.model_settings.get("max_tokens")
            or getattr(request.model, "max_tokens", 0)
            or 0
        )
        raised = min(self._max_output_cap, max(current * 2, 8_192))
        if raised <= current:
            return None
        return {**request.model_settings, "max_tokens": raised}
