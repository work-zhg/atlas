from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any, Protocol
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler

from atlas_engine.runtime.translator import normalize_usage

__all__ = ["ModelObserver", "callback_for"]

logger = logging.getLogger(__name__)


class ModelObserver(Protocol):
    def started(
        self, call_id: UUID, *, model: str, messages: list[dict[str, Any]] | None
    ) -> None: ...

    def finished(
        self,
        call_id: UUID,
        *,
        usage: Mapping[str, int],
        message: dict[str, Any] | None,
        response_model: str | None,
        stop_reason: str | None,
    ) -> None: ...

    def failed(self, call_id: UUID, error: BaseException) -> None: ...


class _ObserverCallback(BaseCallbackHandler):
    def __init__(self, observer: ModelObserver) -> None:
        self._observer = observer

    def on_chat_model_start(
        self, serialized: dict[str, Any], messages: Any, *, run_id: UUID, **kwargs: Any
    ) -> None:
        self._observer.started(run_id, model=_model_of(kwargs), messages=_messages_of(messages))

    def on_llm_start(
        self, serialized: dict[str, Any], prompts: list[str], *, run_id: UUID, **kwargs: Any
    ) -> None:
        self._observer.started(run_id, model=_model_of(kwargs), messages=None)

    def on_llm_end(self, response: Any, *, run_id: UUID, **_kw: Any) -> None:
        generations = [g for batch in (response.generations or []) for g in batch]
        message = getattr(generations[0], "message", None) if generations else None
        meta = getattr(message, "response_metadata", None) or {}
        model = meta.get("model_name") or meta.get("model")
        stop = meta.get("stop_reason") or meta.get("finish_reason")
        self._observer.finished(
            run_id,
            usage=normalize_usage(getattr(message, "usage_metadata", None)),
            message=_message_of(message),
            response_model=str(model) if model else None,
            stop_reason=str(stop) if stop else None,
        )

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **_kw: Any) -> None:
        self._observer.failed(run_id, error)


def callback_for(observer: ModelObserver) -> BaseCallbackHandler:
    return _ObserverCallback(observer)


def _model_of(kwargs: Mapping[str, Any]) -> str:
    params = kwargs.get("invocation_params") or {}
    return str(params.get("model") or params.get("model_name") or "")


def _message_of(message: Any) -> dict[str, Any] | None:
    if message is None:
        return None
    out: dict[str, Any] = {
        "role": getattr(message, "type", "unknown"),
        "content": getattr(message, "content", ""),
    }
    if tool_calls := getattr(message, "tool_calls", None):
        out["tool_calls"] = [
            {"name": c.get("name"), "args": c.get("args")}
            for c in tool_calls
            if isinstance(c, dict)
        ]
    return out


def _messages_of(messages: Any) -> list[dict[str, Any]] | None:
    if not messages or not isinstance(messages, list):
        return None
    batch = messages[0] if isinstance(messages[0], list) else messages
    return [m for m in (_message_of(x) for x in batch) if m is not None]
