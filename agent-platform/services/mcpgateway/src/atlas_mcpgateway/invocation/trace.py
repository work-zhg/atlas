from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from typing import Any

from opentelemetry import context, propagate, trace

logger = logging.getLogger(__name__)

__all__ = ["CallTrace", "setup"]

_configured = False


def setup(endpoint: str | None = None, service_name: str = "atlas-mcpgateway") -> bool:
    global _configured
    if _configured:
        return True
    # 读环境变量：OpenTelemetry 规定的名字，导出组件自己也读它们
    env = os.environ
    if not (
        endpoint
        or env.get("OTEL_EXPORTER_OTLP_ENDPOINT")
        or env.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    ):
        return False
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    resource = Resource.create({"service.name": env.get("OTEL_SERVICE_NAME") or service_name})
    exporter = (
        OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")
        if endpoint
        else OTLPSpanExporter()
    )
    provider = TracerProvider(resource=resource)
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    _configured = True
    logger.info("Trace 经 OTLP 导出")
    return True


class CallTrace:
    @staticmethod
    def attach_incoming(
        headers: Mapping[str, str], meta: Mapping[str, Any] | None = None
    ) -> object | None:
        carrier = {
            k.lower(): v for k, v in headers.items() if k.lower() in ("traceparent", "tracestate")
        }
        if "traceparent" not in carrier and meta and isinstance(meta.get("traceparent"), str):
            carrier = {k: str(meta[k]) for k in ("traceparent", "tracestate") if meta.get(k)}
        if "traceparent" not in carrier:
            return None
        return context.attach(propagate.extract(carrier))

    @staticmethod
    def detach(token: object | None) -> None:
        if token is not None:
            context.detach(token)  # type: ignore[arg-type]

    @staticmethod
    def mark(**attributes: Any) -> None:
        span = trace.get_current_span()
        if not span.is_recording():
            return
        for key, value in attributes.items():
            if value is not None:
                span.set_attribute(f"mcp.gateway.{key}", value)
