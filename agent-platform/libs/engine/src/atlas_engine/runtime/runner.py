from __future__ import annotations

import asyncio
import logging
from collections.abc import (
    AsyncIterator,
    Awaitable,
    Callable,
    Collection,
    Iterator,
    Mapping,
    Sequence,
)
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    ToolMessage,
)

from atlas_engine.contracts import (
    REFUSAL_STOP_REASONS,
    EngineError,
    ModelEmptyResponse,
    ModelOutputTruncated,
    ModelRefused,
    WaitingOn,
    classify,
)
from atlas_engine.contracts.events import Answer, EventFactory, EventType, Thinking, TraceEvent
from atlas_engine.contracts.mcp_naming import mcp_calls
from atlas_engine.contracts.messages import StoredLike
from atlas_engine.contracts.spec import AgentSpec, SkillRefSpec
from atlas_engine.i18n import t
from atlas_engine.kernel.context.recovery import is_output_truncated
from atlas_engine.kernel.middleware.subagents import SUBAGENT_TOOL, task_brief
from atlas_engine.runtime.failures import GatewayFailureExplainer
from atlas_engine.runtime.messages import Transcript, history_messages
from atlas_engine.runtime.skill_events import SkillLoadTracker
from atlas_engine.runtime.tool_registry import TOOL_REGISTRY
from atlas_engine.runtime.translator import (
    extract_text,
    extract_thinking,
    has_thinking,
    normalize_usage,
    thinking_signal,
    tool_calls_from,
    tool_result_from,
)

logger = logging.getLogger(__name__)


class CancelToken(Protocol):
    async def is_cancelled(self) -> bool: ...


Titler = Callable[[str], Awaitable["dict[str, Any] | None"]]


class SegmentInput(Protocol):
    @property
    def spec(self) -> AgentSpec: ...
    @property
    def input_content(self) -> Any: ...
    @property
    def history(self) -> Sequence[StoredLike]: ...
    @property
    def summary(self) -> str | None: ...
    @property
    def start_seq(self) -> int: ...
    @property
    def resume(self) -> bool: ...
    @property
    def base_depth(self) -> int: ...
    @property
    def waiting_on(self) -> Mapping[str, Any]: ...
    @property
    def decisions(self) -> Mapping[str, Any]: ...
    @property
    def approval_mode(self) -> str | None: ...
    @property
    def run_state(self) -> Mapping[str, Any]: ...


class _NeverCancelled:
    async def is_cancelled(self) -> bool:
        return False


class _CancelWatch:
    def __init__(self, cancel: CancelToken, every_s: float) -> None:
        self._cancel = cancel
        self._every_s = every_s
        self._task: asyncio.Task[Any] | None = None
        self._watcher: asyncio.Task[None] | None = None
        self.waiting = False
        self.fired = False

    def start(self) -> None:
        self._watcher = asyncio.create_task(self._watch(), name="run-cancel-watch")

    def stop(self) -> None:
        if self._watcher is not None:
            self._watcher.cancel()

    async def _watch(self) -> None:
        while not self.fired:
            await asyncio.sleep(self._every_s)
            if self.waiting and await self._cancel.is_cancelled() and self.waiting:
                self.fired = True
                if self._task is not None:
                    self._task.cancel()

    def claim(self) -> bool:
        if not self.fired or self._task is None:
            return False
        return self._task.uncancel() == 0

    async def frames(self, stream: AsyncIterator[Any]) -> AsyncIterator[Any]:
        it = aiter(stream)
        while True:
            self._task, self.waiting = asyncio.current_task(), True
            try:
                frame = await anext(it)
            except StopAsyncIteration:
                return
            finally:
                self.waiting = False
            yield frame


def _utcnow() -> datetime:
    return datetime.now(UTC)


_FRAME_CANCEL_CHECK_S = 0.25


def _graph_input(
    history: Sequence[BaseMessage],
    input_content: str | list[dict],
    *,
    resume: bool = False,
    waiting_on: Mapping[str, Any] | None = None,
    decisions: Mapping[str, Any] | None = None,
    approval_mode: str | None = None,
    run_id: UUID | None = None,
    run_state: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    messages = list(history)
    if not resume:
        messages.append(HumanMessage(content=input_content))  # type: ignore[arg-type]
    graph_input: dict[str, Any] = {**(run_state or {}), "messages": messages}
    if run_id is not None:
        graph_input["run_id"] = str(run_id)
    if approval_mode:
        graph_input["approval_mode"] = approval_mode
    if waiting_on:
        graph_input["waiting_on"] = dict(waiting_on)
        graph_input["decisions"] = dict(decisions or {})
    return graph_input


_TITLE_GUARD_S = 30.0

_CUSTOM_EVENTS = {
    "approval.required": EventType.APPROVAL_REQUIRED,
    "context.compacted": EventType.CONTEXT_COMPACTED,
    "context.cleared": EventType.CONTEXT_CLEARED,
    "context.usage": EventType.CONTEXT_USAGE,
    "file.written": EventType.FILE_WRITTEN,
    "file.deleted": EventType.FILE_DELETED,
    "agent.mode": EventType.AGENT_MODE,
    "question.answered": EventType.QUESTION_ANSWERED,
    "takeover.settled": EventType.TAKEOVER_SETTLED,
    "stage.started": EventType.STAGE_STARTED,
    "stage.completed": EventType.STAGE_COMPLETED,
}


def _started_data(spec: AgentSpec, approval_mode: str | None = None) -> dict[str, Any]:
    started: dict[str, Any] = {
        "agent_slug": spec.slug,
        "agent_name": spec.name,
        "model": spec.model.model,
        "params": dict(spec.model.params),
        "effort": spec.model.params.get("effort"),
        "thinking": spec.model.params.get("thinking") or "auto",
        "tools": sorted(spec.tool_names),
        "approval_mode": approval_mode or spec.approval.default_mode,
    }
    if missing := TOOL_REGISTRY.unsupported(spec):
        started["unsupported_tools"] = missing
    return started


class TurnDriver:
    def __init__(
        self,
        run_id: UUID,
        *,
        clock: Callable[[], datetime] | None = None,
        cancel_poll_s: float = 1.0,
    ) -> None:
        self._run_id = run_id
        self._clock = clock or _utcnow
        self._cancel_poll_s = cancel_poll_s
        self._opened: EventFactory | None = None

    def begin(self, segment: SegmentInput) -> TraceEvent:
        self._opened = EventFactory(
            self._run_id,
            self._clock,
            start_seq=segment.start_seq,
            base_depth=segment.base_depth,
        )
        return self.report(
            EventType.RUN_STARTED, _started_data(segment.spec, segment.approval_mode)
        )

    def report(self, kind: EventType, data: dict[str, Any]) -> TraceEvent:
        if self._opened is None:
            raise RuntimeError("先 begin 再发事件")
        return self._opened.make(kind, data)

    def failed_before_start(
        self,
        segment: SegmentInput,
        *,
        kind: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> list[TraceEvent]:
        started = [self.begin(segment)] if self._opened is None else []
        failed = {"error_kind": kind, "message": message, "retryable": False, **(details or {})}
        return [*started, self.report(EventType.RUN_FAILED, failed)]

    async def run(
        self,
        graph: Any,
        segment: SegmentInput,
        *,
        cancel: CancelToken | None = None,
        titler: Titler | None = None,
        transcript: Transcript | None = None,
        notices: Sequence[tuple[EventType, dict[str, Any]]] = (),
        loadable: Sequence[SkillRefSpec] = (),
    ) -> AsyncIterator[TraceEvent]:
        spec = segment.spec
        input_content = segment.input_content
        history = history_messages(segment.history, summary=segment.summary)
        resume, run_id = segment.resume, self._run_id
        waiting_on, decisions = segment.waiting_on, segment.decisions
        approval_mode, run_state = segment.approval_mode, segment.run_state
        spec.validate()

        cancel = cancel or _NeverCancelled()
        transcript = transcript if transcript is not None else Transcript()
        tick = self._clock
        if self._opened is None:
            yield self.begin(segment)
        events = self._opened
        assert events is not None

        for kind, data in notices:
            yield events.make(kind, data)

        answer = Answer()
        thinking = Thinking()
        call: _ModelCall = _ModelCall(started=tick())

        def sealed() -> list[TraceEvent]:
            return [events.make(kind, data) for kind, data in thinking.seal(tick())]

        usage: dict[str, int] = {}
        thinking_seen = False
        refused = False
        settled = {m.tool_call_id for m in history if isinstance(m, ToolMessage)}
        announced = {
            str(call["id"])
            for m in history
            if isinstance(m, AIMessage)
            for call in (*m.tool_calls, *m.invalid_tool_calls)
            if call.get("id")
        }
        abandoned = announced - settled - set(waiting_on or {})
        mcp = mcp_calls(spec.tool_names)
        skills = SkillLoadTracker((*spec.skills, *loadable))
        waits: WaitingOn = {}
        watch = _CancelWatch(cancel, self._cancel_poll_s)
        watch.start()

        try:
            stream = graph.astream(
                _graph_input(
                    history,
                    input_content,
                    resume=resume,
                    waiting_on=waiting_on,
                    decisions=decisions,
                    approval_mode=approval_mode,
                    run_id=run_id,
                    run_state=run_state,
                ),
                stream_mode=["updates", "messages", "custom", "values"],
                subgraphs=True,
            )
            loop = asyncio.get_running_loop()
            next_check = 0.0
            async for ns, mode, chunk in watch.frames(stream):
                now = loop.time()
                if watch.fired or now >= next_check:
                    next_check = now + _FRAME_CANCEL_CHECK_S
                    cancelled = watch.fired or await cancel.is_cancelled()
                else:
                    cancelled = False
                if cancelled:
                    watch.claim()
                    for event in sealed():
                        yield event
                    if usage:
                        yield events.make(EventType.USAGE_UPDATED, dict(usage))
                    yield events.make(
                        EventType.RUN_CANCELLED,
                        {"partial_text_len": len(answer.text)},
                    )
                    return

                local_depth = len(ns)

                if mode == "messages":
                    msg = chunk[0] if isinstance(chunk, tuple) else chunk
                    if local_depth == 0 and isinstance(msg, AIMessageChunk):
                        call.observe(msg.id, tick)
                    for event in _from_messages(
                        chunk, events, answer, local_depth, thinking=thinking, now=tick(), call=call
                    ):
                        yield event
                    if isinstance(msg, AIMessageChunk):
                        meta = getattr(msg, "response_metadata", None) or {}
                        if meta.get("stop_reason") in REFUSAL_STOP_REASONS:
                            refused = True
                        thinking_seen = thinking_seen or has_thinking(msg.content)
                        _accumulate(usage, normalize_usage(msg.usage_metadata))
                elif mode == "updates":
                    fresh: list[BaseMessage] = []
                    if local_depth == 0:
                        for event in sealed():
                            yield event
                        call.restart(tick())
                        fresh = [
                            m
                            for m in _transcript_messages(chunk)
                            if not (isinstance(m, ToolMessage) and m.tool_call_id in settled)
                        ]
                        transcript.extend(fresh)
                    for event in _from_updates(
                        chunk,
                        events,
                        local_depth,
                        answer,
                        settled,
                        announced=announced,
                        abandoned=abandoned,
                        mcp=mcp,
                    ):
                        yield event
                        for kind, data in skills.observe(event.type, event.data):
                            yield events.make(kind, data, local_depth)
                    settled.update(m.tool_call_id for m in fresh if isinstance(m, ToolMessage))
                elif mode == "values" and local_depth == 0 and isinstance(chunk, dict):
                    waits = dict(chunk.get("waiting_on") or {})
                elif mode == "custom" and isinstance(chunk, dict):
                    custom = chunk.get("kind")
                    if custom == "usage.delta":
                        _accumulate(
                            usage,
                            {k: v for k, v in chunk.items() if isinstance(v, int)},
                        )
                    elif custom in _CUSTOM_EVENTS:
                        payload = {k: v for k, v in chunk.items() if k != "kind"}
                        yield events.make(_CUSTOM_EVENTS[custom], payload, local_depth)

        except asyncio.CancelledError:
            if not watch.claim():
                raise
            for event in sealed():
                yield event
            if usage:
                yield events.make(EventType.USAGE_UPDATED, dict(usage))
            yield events.make(EventType.RUN_CANCELLED, {"partial_text_len": len(answer.text)})
            return
        except EngineError as exc:
            for event in sealed():
                yield event
            if usage:
                yield events.make(EventType.USAGE_UPDATED, dict(usage))
            yield events.make(
                EventType.RUN_FAILED,
                {
                    "error_kind": exc.kind,
                    "message": exc.message,
                    "retryable": exc.retryable,
                    **exc.details,
                },
            )
            return
        except Exception as exc:
            classified = GatewayFailureExplainer.explain(exc) or classify(exc)
            logger.warning(
                "run %s 模型调用失败（%s，%s）：%s",
                run_id,
                spec.model.model,
                classified.kind,
                str(exc)[:2000],
            )
            for event in sealed():
                yield event
            if usage:
                yield events.make(EventType.USAGE_UPDATED, dict(usage))
            yield events.make(
                EventType.RUN_FAILED,
                {
                    "error_kind": classified.kind,
                    "message": classified.message,
                    "retryable": classified.retryable,
                    **classified.details,
                },
            )
            return
        finally:
            watch.stop()

        for event in sealed():
            yield event
        if usage:
            usage["thinking_occurred"] = thinking_seen
            yield events.make(EventType.USAGE_UPDATED, dict(usage))

        if answer.text or not waits:
            yield events.make(EventType.MESSAGE_COMPLETED, {"content": answer.content()})

        if waits:
            yield events.make(
                EventType.RUN_SUSPENDED,
                {
                    "waiting_on": [{"tool_call_id": cid, **wait} for cid, wait in waits.items()],
                    "partial_text_len": len(answer.text),
                },
            )
            return

        text = answer.text

        if failed := self._verdict(spec, transcript, text, refused=refused):
            yield events.make(EventType.RUN_FAILED, failed)
            return

        total = usage.get("total_tokens", 0)

        if titler is not None and (title_data := await _generate_title(titler, text)):
            yield events.make(EventType.TITLE_GENERATED, title_data)

        yield events.make(EventType.RUN_FINISHED, {"total_tokens": total, "text_len": len(text)})

    def _verdict(
        self, spec: AgentSpec, transcript: Transcript, text: str, *, refused: bool
    ) -> dict[str, Any] | None:
        if refused:
            return {
                "error_kind": ModelRefused.kind,
                "message": text or t("model.refused"),
                "retryable": False,
            }

        last = next((m for m in reversed(transcript.messages) if isinstance(m, AIMessage)), None)
        if last is not None and is_output_truncated(last) and not last.tool_calls:
            logger.warning(
                "run %s 模型（%s）的回复写到输出上限被截断", self._run_id, spec.model.model
            )
            return {
                "error_kind": ModelOutputTruncated.kind,
                "message": t("model.outputCut"),
                "retryable": ModelOutputTruncated.retryable,
            }

        if not text and not _acted(transcript):
            logger.warning("run %s 模型（%s）这一轮没有任何输出", self._run_id, spec.model.model)
            return {
                "error_kind": ModelEmptyResponse.kind,
                "message": t("model.noReply"),
                "retryable": ModelEmptyResponse.retryable,
            }
        return None


def _acted(transcript: Transcript) -> bool:
    return any(
        isinstance(m, ToolMessage)
        or (isinstance(m, AIMessage) and bool(m.tool_calls or m.invalid_tool_calls))
        for m in transcript.messages
    )


async def _generate_title(titler: Titler, text: str) -> dict[str, Any] | None:
    try:
        async with asyncio.timeout(_TITLE_GUARD_S):
            return await titler(text)
    except Exception:
        return None


_TRANSCRIPT_NODES = frozenset({"model", "tools"})


def _node_updates(chunk: Any) -> Iterator[tuple[str, dict[str, Any]]]:
    if not isinstance(chunk, dict):
        return
    for node, payload in chunk.items():
        for update in payload if isinstance(payload, list) else [payload]:
            if isinstance(update, dict):
                yield node, update


def _transcript_messages(chunk: Any) -> list[BaseMessage]:
    out: list[BaseMessage] = []
    for node, payload in _node_updates(chunk):
        if node not in _TRANSCRIPT_NODES:
            continue
        for message in payload.get("messages") or []:
            if isinstance(message, BaseMessage):
                out.append(message)
    return out


def _accumulate(total: dict[str, int], delta: dict[str, int]) -> None:
    for key, value in delta.items():
        if isinstance(value, int):
            total[key] = total.get(key, 0) + value


class _ModelCall:
    def __init__(self, *, started: datetime) -> None:
        self.started = started
        self.spoke = False
        self._id: str | None = None

    def observe(self, msg_id: str | None, now: Callable[[], datetime]) -> None:
        if msg_id and msg_id != self._id:
            self._id = msg_id
            self.started = now()
            self.spoke = False

    def restart(self, at: datetime) -> None:
        self.started = at
        self.spoke = False
        self._id = None


def _from_messages(
    chunk: Any,
    events: EventFactory,
    answer: Answer,
    depth: int,
    *,
    thinking: Thinking,
    now: datetime,
    call: _ModelCall,
) -> list[TraceEvent]:
    if depth > 0:
        return []
    msg = chunk[0] if isinstance(chunk, tuple) else chunk
    if not isinstance(msg, AIMessageChunk):
        return []
    out: list[TraceEvent] = []
    if reasoning := extract_thinking(msg.content):
        out.extend(events.make(kind, data) for kind, data in thinking.add(reasoning, now))
    signal = thinking_signal(msg.content)
    if signal != "none" and not call.spoke:
        thinking.begin(call.started)
    delta = extract_text(msg.content)
    if signal == "signature" or delta or msg.tool_call_chunks:
        out.extend(events.make(kind, data) for kind, data in thinking.seal(now))
    if delta or msg.tool_call_chunks:
        call.spoke = True
    if not delta:
        return out
    answer.append(delta)
    out.append(events.make(EventType.MESSAGE_DELTA, {"text": delta, "block": answer.index}))
    return out


def _subagent_started(call: dict[str, Any]) -> dict[str, Any]:
    args = call.get("args")
    task = ""
    title = ""
    name = ""
    if isinstance(args, dict):
        task = task_brief(args)
        title = str(args.get("description", ""))
        name = str(args.get("subagent_type", ""))
    return {
        "subagent_run_id": call.get("call_id", ""),
        "name": name,
        "title": title,
        "task": task,
    }


def _from_updates(
    chunk: Any,
    events: EventFactory,
    depth: int,
    answer: Answer,
    settled: Collection[str] = frozenset(),
    *,
    announced: set[str] | None = None,
    abandoned: Collection[str] = frozenset(),
    mcp: Mapping[str, tuple[str, str]] | None = None,
) -> list[TraceEvent]:
    if announced is None:
        announced = set()
    mcp = mcp or {}
    out: list[TraceEvent] = []
    for _node, payload in _node_updates(chunk):
        for message in payload.get("messages") or []:
            for call in tool_calls_from(message):
                if call_id := call.get("call_id"):
                    if call_id in announced:
                        continue
                    announced.add(call_id)
                if depth == 0:
                    answer.seal()
                if depth == 0 and call.get("name") == SUBAGENT_TOOL:
                    out.append(
                        events.make(EventType.SUBAGENT_STARTED, _subagent_started(call), depth)
                    )
                else:
                    if (origin := mcp.get(str(call.get("name")))) is not None:
                        call = {**call, "source": "mcp", "server": origin[0], "tool": origin[1]}
                    out.append(events.make(EventType.TOOL_STARTED, call, depth))

            if (result := tool_result_from(message)) and result.get("call_id") in settled:
                continue
            if result and result.get("call_id") in abandoned:
                continue
            if result:
                failed = result.get("status") == "error"
                if depth == 0 and result.get("name") == SUBAGENT_TOOL:
                    payload = {
                        "subagent_run_id": result.get("call_id", ""),
                        "failed": failed,
                        **result,
                    }
                    out.append(events.make(EventType.SUBAGENT_FINISHED, payload, depth))
                else:
                    out.append(
                        events.make(
                            EventType.TOOL_FAILED if failed else EventType.TOOL_COMPLETED,
                            result,
                            depth,
                        )
                    )

        if (todos := payload.get("todos")) is not None:
            out.append(events.make(EventType.TODOS_UPDATED, {"todos": todos}, depth))

    return out
