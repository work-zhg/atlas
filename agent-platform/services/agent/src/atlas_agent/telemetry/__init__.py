from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..settings import Settings

logger = logging.getLogger(__name__)

__all__ = [
    "forced_trace_id",
    "make_id_generator",
    "setup_telemetry",
    "shutdown_telemetry",
    "tracer",
]

_provider = None

_FORCED_TRACE_ID: ContextVar[int | None] = ContextVar("atlas_forced_trace_id", default=None)


@contextmanager
def forced_trace_id(value: int | None) -> Iterator[None]:
    token = _FORCED_TRACE_ID.set(value)
    try:
        yield
    finally:
        _FORCED_TRACE_ID.reset(token)


def make_id_generator() -> Any:
    from opentelemetry.sdk.trace.id_generator import RandomIdGenerator

    class _RunIdGenerator(RandomIdGenerator):
        def generate_trace_id(self) -> int:
            forced = _FORCED_TRACE_ID.get()
            return forced if forced else super().generate_trace_id()

    return _RunIdGenerator()


def setup_telemetry(settings: Settings) -> None:
    global _provider
    if not settings.otel_enabled:
        logger.info("遥测未启用（otel_enabled=false）")
        return
    if _provider is not None:
        return

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider = TracerProvider(
            resource=Resource.create({"service.name": settings.otel_service_name}),
            id_generator=make_id_generator(),
        )
        provider.add_span_processor(
            BatchSpanProcessor(
                OTLPSpanExporter(endpoint=f"{settings.otel_endpoint.rstrip('/')}/v1/traces")
            )
        )
        trace.set_tracer_provider(provider)
        _provider = provider
        logger.info("遥测已启用 → %s", settings.otel_endpoint)
    except Exception:
        logger.exception("遥测装配失败，本进程将不产生 span")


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


def tracer():
    from opentelemetry import trace

    return trace.get_tracer("atlas.server")
