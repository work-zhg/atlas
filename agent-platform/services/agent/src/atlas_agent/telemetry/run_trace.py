from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_tenancy import TenantScope

from . import content
from . import semconv as sc

if TYPE_CHECKING:
    from datetime import datetime

    from atlas_engine.contracts.events import TraceEvent

    from ..executor.segment_data import Segment

logger = logging.getLogger(__name__)

__all__ = ["RunTrace"]

_NS = 1_000_000_000

_USAGE = {
    "input_tokens": (sc.ATLAS_USAGE_INPUT, sc.USAGE_INPUT),
    "output_tokens": (sc.ATLAS_USAGE_OUTPUT, sc.USAGE_OUTPUT),
    "cache_read": (sc.ATLAS_USAGE_CACHE_READ, sc.USAGE_CACHE_READ),
    "cache_creation": (sc.ATLAS_USAGE_CACHE_CREATION, sc.USAGE_CACHE_CREATION),
    "thinking_tokens": (sc.ATLAS_USAGE_REASONING, sc.USAGE_REASONING),
}


def _ns(ts: datetime) -> int:
    return int(ts.timestamp() * _NS)


def _run_trace_id(run_id: str) -> int | None:
    try:
        return UUID(run_id).int
    except ValueError:
        return None


def _text_of(blocks: Any) -> str:
    if isinstance(blocks, str):
        return blocks
    if isinstance(blocks, list):
        texts = [b.get("text", "") for b in blocks if isinstance(b, dict)]
        kinds = [b.get("type") for b in blocks if isinstance(b, dict)]
        return "".join(str(t) for t, k in zip(texts, kinds, strict=True) if k == "text")
    return ""


class RunTrace:
    def __init__(
        self,
        root: Any,
        run_id: str,
        *,
        kind: str = "native",
        base_depth: int = 0,
        model: str = "",
        started_ns: int | None = None,
    ) -> None:
        self._root = root
        self._run_id = run_id
        self._kind = kind
        self._base_depth = base_depth
        self._model = model
        self._started_ns = started_ns
        self._current: Any = None
        self._children: dict[str, Any] = {}

    @classmethod
    def start(cls, segment: Segment, *, run_id: str, parent_run_id: str | None = None) -> RunTrace:
        import time

        from opentelemetry import trace as ot

        from . import tracer

        spec = segment.spec
        thread = getattr(segment, "thread", None)
        thread_id = str(segment.thread_id)
        session_id = str(getattr(thread, "stream_thread_id", None) or thread_id)
        user_id = getattr(thread, "created_by_uuid", None)
        resumed = bool(getattr(segment, "resume", False))

        attributes: dict[str, Any] = {
            sc.OPERATION_NAME: sc.OP_INVOKE_AGENT,
            sc.AGENT_NAME: spec.slug,
            sc.REQUEST_MODEL: spec.model.model,
            sc.CONVERSATION_ID: session_id,
            sc.RUN_ID: run_id,
            sc.AGENT_KIND: spec.kind,
            sc.THREAD_ID: thread_id,
            sc.RESUMED: resumed,
            sc.LF_SESSION_ID: session_id,
            sc.LF_TRACE_NAME: spec.slug,
            sc.LF_TRACE_TAGS: [spec.kind, spec.slug],
            sc.LF_OBSERVATION_TYPE: sc.OBS_AGENT,
            f"{sc.LF_TRACE_METADATA}run_id": run_id,
            f"{sc.LF_TRACE_METADATA}thread_id": thread_id,
        }
        if user_id is not None:
            attributes[sc.LF_USER_ID] = str(user_id)
        tenant = getattr(thread, "tenant_uuid", None) or TenantScope.current()
        if tenant is not None:
            attributes[sc.TENANT_ID] = str(tenant)
            attributes[f"{sc.LF_TRACE_METADATA}tenant_id"] = str(tenant)
        from ..instance import instance_id

        attributes["atlas.instance"] = instance_id()
        if takeover := getattr(segment, "takeover", None):
            attributes["atlas.resumed_from"] = takeover
        if parent_run_id:
            attributes[sc.PARENT_RUN_ID] = parent_run_id
            attributes[f"{sc.LF_TRACE_METADATA}parent_run_id"] = parent_run_id
        environment = _environment()
        if environment:
            attributes[sc.LF_ENVIRONMENT] = environment
        user_input = getattr(segment, "input_content", None)
        if not resumed and (text := content.render(user_input, "io")) is not None:
            attributes[sc.LF_TRACE_INPUT] = text

        from opentelemetry.context import Context

        from . import forced_trace_id

        started_ns = time.time_ns()
        with forced_trace_id(_run_trace_id(run_id)):
            span = tracer().start_span(
                f"invoke_agent {spec.slug}",
                context=Context(),
                kind=ot.SpanKind.SERVER,
                start_time=started_ns,
                attributes=attributes,
            )
        return cls(
            span,
            run_id,
            kind=spec.kind,
            base_depth=int(getattr(segment, "base_depth", 0) or 0),
            model=spec.model.model,
            started_ns=started_ns,
        )

    def __enter__(self) -> RunTrace:
        from opentelemetry import trace as ot

        self._current = ot.use_span(self._root, end_on_exit=False)
        with _quiet():
            self._current.__enter__()
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._current is not None:
            with _quiet():
                self._current.__exit__(None, None, None)
            self._current = None
        self.close()

    def observe(self, event: TraceEvent) -> None:
        try:
            self._observe(event)
        except Exception:
            logger.debug("事件转 span 失败：%s", event.type, exc_info=True)

    def _observe(self, event: TraceEvent) -> None:
        from atlas_engine.contracts.events import EventType

        kind = event.type
        data = event.data or {}

        if event.depth > self._base_depth:
            return

        if kind is EventType.TOOL_STARTED:
            attributes: dict[str, Any] = {
                sc.OPERATION_NAME: sc.OP_EXECUTE_TOOL,
                sc.TOOL_NAME: str(data.get("name", "")),
                sc.TOOL_CALL_ID: str(data.get("call_id", "")),
                sc.LF_OBSERVATION_TYPE: sc.OBS_TOOL,
            }
            args = data.get("args", data.get("args_preview"))
            if (text := content.render(args, "io")) is not None:
                attributes[sc.LF_OBSERVATION_INPUT] = text
            self._open(
                key=str(data.get("call_id") or data.get("name") or ""),
                name=f"execute_tool {data.get('name', '')}".strip(),
                ts=event.ts,
                attributes=attributes,
            )
        elif kind is EventType.TOOL_UPDATED:
            span = self._children.get(str(data.get("call_id") or ""))
            if span is not None:
                if name := data.get("name"):
                    span.update_name(f"execute_tool {name}")
                    span.set_attribute(sc.TOOL_NAME, str(name))
                args = data.get("args", data.get("args_preview"))
                if (text := content.render(args, "io")) is not None:
                    span.set_attribute(sc.LF_OBSERVATION_INPUT, text)
        elif kind in (EventType.TOOL_COMPLETED, EventType.TOOL_FAILED):
            failed = kind is EventType.TOOL_FAILED
            result = data.get("result_preview") or data.get("error") or data.get("result")
            self._close(
                str(data.get("call_id") or data.get("name") or ""),
                ts=event.ts,
                failed=failed,
                message=str(data.get("result_preview") or data.get("status") or ""),
                output=content.render(result, "io"),
            )
            if failed and data.get("error_kind") == "auto_mode_denied":
                self._point(
                    "tool.denied",
                    {
                        sc.TOOL_CALL_ID: str(data.get("call_id", "")),
                        "reason": str(data.get("denied_reason", "")),
                    },
                    event.ts,
                )
        elif kind is EventType.SUBAGENT_STARTED:
            self._open(
                key=str(data.get("subagent_run_id", "")),
                name=f"invoke_agent {data.get('name', '')}".strip(),
                ts=event.ts,
                attributes={
                    sc.OPERATION_NAME: sc.OP_INVOKE_AGENT,
                    sc.SUBAGENT_NAME: str(data.get("name", "")),
                    sc.LF_OBSERVATION_TYPE: sc.OBS_AGENT,
                },
            )
        elif kind is EventType.SUBAGENT_FINISHED:
            self._close(
                str(data.get("subagent_run_id", "")),
                ts=event.ts,
                failed=data.get("status") not in (None, "success"),
                message=str(data.get("status") or ""),
            )
        elif kind is EventType.USAGE_UPDATED:
            self._usage(data, ts=event.ts)
        elif kind is EventType.MESSAGE_COMPLETED:
            if (text := content.render(_text_of(data.get("content")), "io")) is not None:
                self._root.set_attribute(sc.LF_TRACE_OUTPUT, text)
        elif kind is EventType.AGENT_MODE:
            self._point(
                "agent.mode",
                {
                    "requested": str(data.get("requested") or ""),
                    "effective": str(data.get("effective") or ""),
                    "degraded": bool(data.get("degraded")),
                },
                event.ts,
            )
        elif kind is EventType.CONTEXT_COMPACTED:
            self._point("context.compacted", _ints(data), event.ts)
        elif kind is EventType.SESSION_LOST:
            self._point("session.lost", {}, event.ts)
        elif kind in (EventType.RUN_FAILED, EventType.RUN_CANCELLED):
            from opentelemetry.trace import Status, StatusCode

            self._root.set_status(Status(StatusCode.ERROR, str(data.get("message") or kind.value)))
            if error_kind := data.get("error_kind"):
                self._root.set_attribute("error.type", str(error_kind))

    def close(self) -> None:
        from opentelemetry.trace import Status, StatusCode

        for key, span in list(self._children.items()):
            with _quiet():
                span.set_status(Status(StatusCode.ERROR, "run 结束时该调用仍未完成"))
                span.end()
            self._children.pop(key, None)
        with _quiet():
            self._root.end()

    def _open(self, *, key: str, name: str, ts: datetime, attributes: dict) -> None:
        if not key or key in self._children:
            return
        from opentelemetry import trace as ot

        from . import tracer

        ctx = ot.set_span_in_context(self._root)
        self._children[key] = tracer().start_span(
            name or "execute_tool",
            context=ctx,
            start_time=_ns(ts),
            attributes={**attributes, sc.RUN_ID: self._run_id},
        )

    def _close(
        self, key: str, *, ts: datetime, failed: bool, message: str, output: str | None = None
    ) -> None:
        span = self._children.pop(key, None)
        if span is None:
            return
        from opentelemetry.trace import Status, StatusCode

        if output is not None:
            span.set_attribute(sc.LF_OBSERVATION_OUTPUT, output)
        if failed:
            span.set_status(Status(StatusCode.ERROR, message or "工具调用失败"))
        span.end(end_time=_ns(ts))

    def _point(self, name: str, attributes: dict[str, Any], ts: datetime) -> None:
        self._root.add_event(name, attributes=attributes, timestamp=_ns(ts))
        from opentelemetry import trace as ot

        from . import tracer

        span = tracer().start_span(
            name,
            context=ot.set_span_in_context(self._root),
            start_time=_ns(ts),
            attributes={
                **attributes,
                sc.LF_OBSERVATION_TYPE: sc.OBS_EVENT,
                sc.RUN_ID: self._run_id,
            },
        )
        span.end(end_time=_ns(ts))

    def _usage(self, data: dict, *, ts: datetime) -> None:
        for key, (total_attr, _) in _USAGE.items():
            value = data.get(key)
            if isinstance(value, int):
                self._root.set_attribute(total_attr, value)
        if self._kind != "cli":
            return

        from opentelemetry import trace as ot

        from . import tracer

        model = str(data.get("model") or self._model)
        attributes: dict[str, Any] = {
            sc.OPERATION_NAME: sc.OP_CHAT,
            sc.REQUEST_MODEL: model,
            sc.RESPONSE_MODEL: model,
            sc.USAGE_SCOPE: "turn",
            sc.LF_OBSERVATION_TYPE: sc.OBS_GENERATION,
            sc.RUN_ID: self._run_id,
        }
        for key, (_, call_attr) in _USAGE.items():
            value = data.get(key)
            if isinstance(value, int):
                attributes[call_attr] = value
        span = tracer().start_span(
            f"chat {model}".strip(),
            context=ot.set_span_in_context(self._root),
            kind=ot.SpanKind.CLIENT,
            start_time=self._started_ns,
            attributes=attributes,
        )
        span.end(end_time=_ns(ts))


def _environment() -> str | None:
    try:
        from ..settings import get_settings

        return get_settings().otel_environment
    except Exception:
        return None


def _ints(data: dict) -> dict[str, int]:
    return {k: v for k, v in data.items() if isinstance(v, int)}


class _quiet:
    def __enter__(self) -> None:
        return None

    def __exit__(self, exc_type: type | None, *_: object) -> bool:
        if exc_type is not None:
            logger.debug("span 收尾失败", exc_info=True)
        return True
