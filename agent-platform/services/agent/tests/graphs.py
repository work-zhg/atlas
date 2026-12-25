from __future__ import annotations

from typing import Any

from atlas_agent.executor.segment_data import Segment
from atlas_engine.contracts.events import EventType, TraceEvent
from atlas_engine.kernel.context import (
    CallRecovery,
    Compactor,
    ContextBudget,
    ContextMiddleware,
    Reminders,
    ResultClearing,
    ResultOffloader,
)
from atlas_engine.runtime.assemble import Capabilities, GraphBuilder
from atlas_engine.runtime.messages import Transcript, map_messages
from atlas_engine.runtime.runner import TurnDriver
from langchain_core.messages import HumanMessage

__all__ = ["build_graph", "context_pipeline", "run_agent", "run_to_end"]


def build_graph(spec: Any, model: Any, *, context: Any = None, judge: Any = None, **caps: Any):
    if "extra_tools" in caps:
        caps["tools"] = caps.pop("extra_tools")
    return GraphBuilder.wire(spec, Capabilities(model=model, **caps), context=context, judge=judge)


def context_pipeline(
    *,
    context_window: int,
    trigger_ratio: float,
    keep_recent_turns: int,
    summarizer: Any,
    cls: type[ContextMiddleware] = ContextMiddleware,
    max_output_tokens: int = 0,
    clear_ratio: float | None = None,
    warn_ratio: float | None = None,
    keep_recent_tool_results: int = 5,
    cache_expired: bool = False,
    workspace: Any = None,
    restore_files: int = 5,
    on_compacted: Any = None,
    failure_count: int = 0,
    on_failed: Any = None,
    max_output_cap: int | None = None,
    reminders: Reminders | None = None,
    offloader: ResultOffloader | None = None,
) -> ContextMiddleware:
    compactor = Compactor(
        summarizer=summarizer,
        keep_recent_turns=keep_recent_turns,
        workspace=workspace,
        restore_files=restore_files,
        failure_count=failure_count,
        on_failed=on_failed,
        on_compacted=on_compacted,
    )
    return cls(
        budget=ContextBudget(
            context_window=context_window,
            max_output_tokens=max_output_tokens,
            compact_ratio=trigger_ratio,
            clear_ratio=clear_ratio,
            warn_ratio=warn_ratio,
        ),
        clearing=ResultClearing(keep_recent=keep_recent_tool_results, cache_expired=cache_expired),
        compactor=compactor,
        recovery=CallRecovery(compactor=compactor, max_output_cap=max_output_cap),
        reminders=reminders,
        offloader=offloader,
    )


def run_agent(
    spec: Any,
    model: Any,
    *,
    run_id: Any,
    input_content: Any,
    history: Any = (),
    cancel: Any = None,
    clock: Any = None,
    titler: Any = None,
    transcript: Any = None,
    resume: bool = False,
    base_depth: int = 0,
    start_seq: int = 0,
    waiting_on: Any = None,
    decisions: Any = None,
    approval_mode: str | None = None,
    run_state: Any = None,
    **capabilities: Any,
):
    graph = build_graph(spec, model, **capabilities)
    segment = Segment(
        spec=spec,
        input_content=input_content,
        thread=None,  # type: ignore[arg-type]
        history=map_messages(list(history)),
        resume=resume,
        base_depth=base_depth,
        start_seq=start_seq,
        waiting_on=dict(waiting_on or {}),
        decisions=dict(decisions or {}),
        approval_mode=approval_mode,
        run_state=dict(run_state or {}),
    )
    return TurnDriver(run_id, clock=clock).run(
        graph,
        segment,
        cancel=cancel,
        titler=titler,
        transcript=transcript,
    )


async def run_to_end(
    spec: Any,
    model: Any,
    *,
    run_id: Any,
    input_content: str,
    spawner: Any,
    max_segments: int = 5,
    **kw: Any,
) -> list[TraceEvent]:
    history: list[Any] = [HumanMessage(content=input_content)]
    events: list[TraceEvent] = []
    waiting_on: dict[str, Any] = {}
    for segment in range(max_segments):
        transcript = Transcript()
        async for event in run_agent(
            spec,
            model,
            run_id=run_id,
            input_content="" if segment else input_content,
            history=history if segment else (),
            resume=bool(segment),
            start_seq=events[-1].seq if events else 0,
            waiting_on=waiting_on or None,
            decisions={w["token"]: spawner.result(w["token"]) for w in waiting_on.values()},
            transcript=transcript,
            spawner=spawner,
            **kw,
        ):
            events.append(event)
        history.extend(transcript.messages)
        if events[-1].type is not EventType.RUN_SUSPENDED:
            return events
        waits = events[-1].data["waiting_on"]
        assert all(w["reason"] == "subagent" for w in waits), waits
        waiting_on = {
            w["tool_call_id"]: {"reason": w["reason"], "token": w["token"]} for w in waits
        }
    raise AssertionError(f"{max_segments} 段之后还在挂起")
