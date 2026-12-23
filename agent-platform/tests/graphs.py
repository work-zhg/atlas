"""测试用的装配捷径 —— 走真实的 GraphBuilder，不 mock。

engine 的 agent.py 防腐层删除之后，spec → 图的装配住在 server
（executor/build.py）。测试从这里走同一条路径：装配策略被测到的
是真的，不是测试自己拼的一份。
"""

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
    """spec + 模型 + 能力 → 图。context、judge 直接交造好的那一份；extra_tools 即
    Capabilities.tools。
    """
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
    """按档位工作的完整上下文流水线（压缩开着、知道窗口）—— 与 ContextManager 装的同构。"""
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
    """spec + model + 能力对象 → TraceEvent 流。

    capabilities 直接透传 build_graph（filesystem / sandbox / approvals /
    context / skills / extra_tools / subagents）；cancel / clock / titler /
    transcript / resume 是 runner 的注入点，随 run() 走；waiting_on / decisions 是
    续跑时交回图的挂起现场（contracts/suspension.py），run_state 是上一段落库的图 state。

    approval_mode：本段的审批模式。生产路径上执行器总会交进来（run.approval_mode 解析后），
    不传时图按 spec.approval.default_mode 判定。

    history 用 LangChain 消息写（测试好读）；交给 runner 的是存储格式（map_messages，不补悬空 ——
    和库里一样：挂起时在等的调用本来就是悬空的）。
    """
    graph = build_graph(spec, model, **capabilities)
    segment = Segment(
        spec=spec,
        input_content=input_content,
        thread=None,  # type: ignore[arg-type]  # runner 不读会话行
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
    """跑一个会派 SubAgent 的 run 直到结束：挂起了就按执行器的方式续跑。

    每段都重新装图（同一个 model / spawner），续跑的入参与执行器一致：消息原样
    （上一段的 transcript 接在后面）+ waiting_on + decisions（spawner.result 给的结论），
    事件序号接着上一段往下数。返回各段事件拼起来的完整流。
    """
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
