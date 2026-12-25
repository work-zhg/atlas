from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from importlib.util import find_spec
from typing import Any

from atlas_lifecycle import PROBE_PATHS
from opentelemetry import propagate, trace
from opentelemetry.context import Context
from opentelemetry.sdk.trace.sampling import ALWAYS_ON, Decision, Sampler, SamplingResult
from opentelemetry.trace import Link, SpanKind, Status, StatusCode, TraceState
from opentelemetry.util.types import Attributes

from .settings import KnowledgeSettings

__all__ = [
    "content",
    "current_trace_id",
    "set_content",
    "setup_telemetry",
    "shutdown_telemetry",
    "trace_requests",
    "tracer",
]

logger = logging.getLogger(__name__)

_provider: Any = None
_capture = "off"
_max_chars = 32_768
_ORDER = {"off": 0, "io": 1, "full": 2}

SPAN_KIND = "openinference.span.kind"


def setup_telemetry(settings: KnowledgeSettings, *, service_name: str | None = None) -> None:
    global _provider, _capture, _max_chars
    _capture = settings.otel_capture_content
    _max_chars = settings.otel_content_max_chars
    if not settings.otel_enabled or _provider is not None:
        return
    try:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider = TracerProvider(
            resource=Resource.create({"service.name": service_name or settings.otel_service_name}),
            sampler=_DropHealth(),
        )
        provider.add_span_processor(
            BatchSpanProcessor(
                OTLPSpanExporter(endpoint=f"{settings.otel_endpoint.rstrip('/')}/v1/traces")
            )
        )
        trace.set_tracer_provider(provider)
        _provider = provider
        logger.info("遥测已启用 → %s（内容档位 %s）", settings.otel_endpoint, _capture)
    except Exception:
        logger.exception("遥测装配失败，本进程将不产生 span")


class _DropHealth(Sampler):
    def should_sample(
        self,
        parent_context: Context | None,
        trace_id: int,
        name: str,
        kind: SpanKind | None = None,
        attributes: Attributes = None,
        links: Sequence[Link] | None = None,
        trace_state: TraceState | None = None,
    ) -> SamplingResult:
        parent = trace.get_current_span(parent_context).get_span_context()
        if parent.is_valid and not parent.trace_flags.sampled:
            return SamplingResult(Decision.DROP)
        if not parent.is_valid and (attributes or {}).get("url.path") in PROBE_PATHS:
            return SamplingResult(Decision.DROP)
        return ALWAYS_ON.should_sample(
            parent_context, trace_id, name, kind, attributes, links, trace_state
        )

    def get_description(self) -> str:
        return "DropHealth"


def shutdown_telemetry() -> None:
    global _provider
    if _provider is None:
        return
    try:
        _provider.shutdown()
    except Exception:
        logger.warning("遥测 flush 失败", exc_info=True)
    finally:
        _provider = None


def tracer() -> trace.Tracer:
    return trace.get_tracer("atlas_knowledge")


def current_trace_id() -> str | None:
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None


def content(value: Any, *, level: str = "io") -> str | None:
    if _ORDER[_capture] < _ORDER[level]:
        return None
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    if len(text) > _max_chars:
        text = text[:_max_chars] + f"…（已截断，原长 {len(text)}）"
    return text


def set_content(
    span: trace.Span, *, input: Any = None, output: Any = None, level: str = "io"
) -> None:
    if input is not None and (v := content(input, level=level)) is not None:
        span.set_attribute("langfuse.observation.input", v)
    if output is not None and (v := content(output, level=level)) is not None:
        span.set_attribute("langfuse.observation.output", v)


def trace_requests(app: Any) -> None:
    if find_spec("fastapi.telemetry") is not None:
        return

    @app.middleware("http")
    async def _trace(request: Any, call_next: Callable[[Any], Awaitable[Any]]) -> Any:
        if request.url.path in PROBE_PATHS:
            return await call_next(request)
        ctx = propagate.extract(dict(request.headers))
        with tracer().start_as_current_span(
            f"{request.method} {request.url.path}", context=ctx, kind=SpanKind.SERVER
        ) as span:
            span.set_attribute("http.request.method", request.method)
            span.set_attribute("url.path", request.url.path)
            response = await call_next(request)
            span.set_attribute("http.response.status_code", response.status_code)
            if response.status_code >= 500:
                span.set_status(Status(StatusCode.ERROR))
            return response
