from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any
from uuid import UUID

from . import content
from . import semconv as sc

logger = logging.getLogger(__name__)

__all__ = ["ModelSpanObserver"]


class ModelSpanObserver:
    def __init__(self) -> None:
        self._spans: dict[UUID, Any] = {}

    def started(self, call_id: UUID, *, model: str, messages: list[dict[str, Any]] | None) -> None:
        try:
            from opentelemetry import trace as ot

            from . import tracer

            self._spans[call_id] = tracer().start_span(
                f"chat {model}".strip(),
                kind=ot.SpanKind.CLIENT,
                attributes={
                    sc.OPERATION_NAME: sc.OP_CHAT,
                    sc.REQUEST_MODEL: model,
                    sc.LF_OBSERVATION_TYPE: sc.OBS_GENERATION,
                },
            )
            if (text := content.render(messages, "full")) is not None:
                self._spans[call_id].set_attribute(sc.LF_OBSERVATION_INPUT, text)
        except Exception:
            logger.debug("模型 span 开启失败", exc_info=True)

    def finished(
        self,
        call_id: UUID,
        *,
        usage: Mapping[str, int],
        message: dict[str, Any] | None,
        response_model: str | None,
        stop_reason: str | None,
    ) -> None:
        span = self._spans.pop(call_id, None)
        if span is None:
            return
        try:
            for attr, key in (
                (sc.USAGE_INPUT, "input_tokens"),
                (sc.USAGE_OUTPUT, "output_tokens"),
                (sc.USAGE_CACHE_READ, "cache_read"),
                (sc.USAGE_CACHE_CREATION, "cache_creation"),
                (sc.USAGE_REASONING, "thinking_tokens"),
            ):
                if isinstance(usage.get(key), int):
                    span.set_attribute(attr, usage[key])
            if (text := content.render(message, "full")) is not None:
                span.set_attribute(sc.LF_OBSERVATION_OUTPUT, text)
            if response_model:
                span.set_attribute(sc.RESPONSE_MODEL, response_model)
            if stop_reason:
                span.set_attribute(sc.FINISH_REASONS, [stop_reason])
        except Exception:
            logger.debug("模型 span 用量填充失败", exc_info=True)
        finally:
            span.end()

    def failed(self, call_id: UUID, error: BaseException) -> None:
        span = self._spans.pop(call_id, None)
        if span is None:
            return
        try:
            from opentelemetry.trace import Status, StatusCode

            span.set_status(Status(StatusCode.ERROR, str(error)))
            span.set_attribute("error.type", type(error).__name__)
        finally:
            span.end()
