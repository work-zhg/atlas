from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from atlas_agent.settings import Settings
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import AgentSpec, CompactionSpec, LimitSpec, ModelSpec
from atlas_engine.kernel.context import SUMMARY_PREFIX, ContextMiddleware, estimate_tokens
from atlas_engine.kernel.context._split import would_split_tool_pair
from atlas_engine.kernel.context.compactor import facts_from
from atlas_engine.runtime.summarize import Summarizer
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    ToolMessage,
)

from tests.graphs import context_pipeline
from tests.graphs import run_agent as run

from .fakes import TurnModel, text_model

RUN_ID = UUID("88888888-8888-8888-8888-888888888888")

_BULK = "数据行" * 200

_TIGHT_WINDOW = 8_000


def build_history(rounds: int = 30) -> list[BaseMessage]:
    out: list[BaseMessage] = []
    for i in range(rounds):
        call_id = f"call_{i}"
        out.append(HumanMessage(content=f"第 {i} 个问题：{_BULK[:80]}", id=f"h{i}"))
        out.append(
            AIMessage(
                content="",
                id=f"a{i}",
                tool_calls=[{"name": "lookup", "args": {"q": str(i)}, "id": call_id}],
            )
        )
        out.append(ToolMessage(content=f"{_BULK}", tool_call_id=call_id, name="lookup", id=f"t{i}"))
        out.append(AIMessage(content=f"第 {i} 轮的结论。", id=f"r{i}"))
    return out


class RecordingSummarizer:
    def __init__(self, text: str = "早期对话摘要：用户在做数据核对。") -> None:
        self.text = text
        self.calls: list[list[BaseMessage]] = []

    async def __call__(self, messages: list[BaseMessage]) -> str:
        self.calls.append(list(messages))
        return self.text


def _spec(**over: Any) -> AgentSpec:
    base: dict[str, Any] = {
        "slug": "long",
        "name": "长会话",
        "system_prompt": "p",
        "model": ModelSpec(model="claude-sonnet-5"),
        "limits": LimitSpec(timeout_s=60),
        "compaction": CompactionSpec(keep_recent_turns=3),
    }
    base.update(over)
    return AgentSpec(**base)


def test_naive_split_would_break_pairs() -> None:
    facts = facts_from(build_history(30))
    broken = [i for i in range(1, len(facts)) if would_split_tool_pair(facts, i)]
    assert broken, "构造的历史里没有可被切断的配对，这个测试就没有意义"


def _rewritten(result: dict[str, Any]) -> list[Any]:
    from langgraph.graph.message import REMOVE_ALL_MESSAGES

    msgs = result["messages"]
    assert msgs[0].type == "remove" and msgs[0].id == REMOVE_ALL_MESSAGES
    return msgs[1:]


async def test_compaction_never_orphans_a_tool_result() -> None:
    history = build_history(30)
    summarizer = RecordingSummarizer()

    captured: dict[str, Any] = {}

    class Spy(ContextMiddleware):
        async def abefore_model(self, state: Any, runtime: Any = None) -> Any:
            result = await super().abefore_model(state, runtime)
            if result is not None:
                captured["result"] = result
                captured["before"] = list(state.get("messages") or [])
            return result

    middleware = context_pipeline(
        cls=Spy,
        context_window=_TIGHT_WINDOW,
        trigger_ratio=0.75,
        keep_recent_turns=3,
        summarizer=summarizer,
    )

    events = [
        e
        async for e in run(
            _spec(),
            run_id=RUN_ID,
            model=TurnModel(scripts=[[AIMessageChunk(content="好的。")]]),
            input_content="继续",
            history=history,
            context=middleware,
        )
    ]

    assert "result" in captured, "30 轮历史没有触发压缩"

    kept = _rewritten(captured["result"])[1:]

    issued: set[str] = set()
    answered: set[str] = set()
    for message in kept:
        for call in getattr(message, "tool_calls", None) or []:
            issued.add(str(call["id"]))
        if call_id := getattr(message, "tool_call_id", None):
            answered.add(str(call_id))

    assert not (answered - issued), f"保留区里有孤立的 tool_result：{answered - issued}"
    assert EventType.RUN_FAILED not in [e.type for e in events], next(
        (e.data for e in events if e.type is EventType.RUN_FAILED), None
    )


async def test_keeps_requested_recent_turns() -> None:
    history = build_history(30)
    summarizer = RecordingSummarizer()
    middleware = context_pipeline(
        context_window=_TIGHT_WINDOW, trigger_ratio=0.75, keep_recent_turns=3, summarizer=summarizer
    )

    result = await middleware.abefore_model({"messages": history})
    assert result is not None

    rewritten = _rewritten(result)
    assert rewritten[0].type == "ai" and str(rewritten[0].content).startswith(SUMMARY_PREFIX)
    kept = rewritten[1:]
    starts = [m for m in kept if m.type == "human" and not getattr(m, "tool_call_id", None)]
    assert len(starts) == 3, f"应保留 3 个回合，实际 {len(starts)}"


async def test_emits_context_compacted_event() -> None:
    events = [
        e
        async for e in run(
            _spec(),
            run_id=RUN_ID,
            model=TurnModel(scripts=[[AIMessageChunk(content="好的。")]]),
            input_content="继续",
            history=build_history(30),
            context=context_pipeline(
                context_window=_TIGHT_WINDOW,
                trigger_ratio=0.75,
                keep_recent_turns=3,
                summarizer=RecordingSummarizer(),
            ),
        )
    ]

    compacted = [e for e in events if e.type is EventType.CONTEXT_COMPACTED]
    assert compacted, "没有产出 context.compacted 事件"

    data = compacted[0].data
    assert data["messages_summarized"] > 0
    assert data["tokens_after"] < data["tokens_before"], "压缩后 token 没有下降"
    assert data["degraded"] is False
    assert "摘要" in data["summary"]


async def test_summary_model_output_is_not_streamed_as_the_answer() -> None:
    summary_model = text_model("<analysis>草稿：逐条整理</analysis><summary>早期对话摘要</summary>")
    summarizer = Summarizer(lambda _spec: summary_model, model="m-summary")
    events = [
        e
        async for e in run(
            _spec(),
            run_id=RUN_ID,
            model=TurnModel(scripts=[[AIMessageChunk(content="好的。")]]),
            input_content="继续",
            history=build_history(30),
            context=context_pipeline(
                context_window=_TIGHT_WINDOW,
                trigger_ratio=0.75,
                keep_recent_turns=3,
                summarizer=summarizer,
            ),
        )
    ]
    compacted = next(e for e in events if e.type is EventType.CONTEXT_COMPACTED)
    assert compacted.data["summary"] == "早期对话摘要"
    deltas = "".join(
        str(e.data.get("text", "")) for e in events if e.type is EventType.MESSAGE_DELTA
    )
    assert deltas == "好的。"
    assert events[-1].type is EventType.RUN_FINISHED and events[-1].data["text_len"] == len(
        "好的。"
    )


async def test_compaction_does_not_replay_kept_tool_calls() -> None:
    events = [
        e
        async for e in run(
            _spec(),
            run_id=RUN_ID,
            model=TurnModel(scripts=[[AIMessageChunk(content="好的。")]]),
            input_content="继续",
            history=build_history(30),
            context=context_pipeline(
                context_window=_TIGHT_WINDOW,
                trigger_ratio=0.75,
                keep_recent_turns=3,
                summarizer=RecordingSummarizer(),
            ),
        )
    ]

    assert any(e.type is EventType.CONTEXT_COMPACTED for e in events), "没有触发压缩"
    assert [e.data for e in events if e.type is EventType.TOOL_STARTED] == []


async def test_summary_failure_degrades_but_continues() -> None:
    async def broken(_messages: list[BaseMessage]) -> str:
        raise RuntimeError("haiku 挂了")

    events = [
        e
        async for e in run(
            _spec(),
            run_id=RUN_ID,
            model=TurnModel(scripts=[[AIMessageChunk(content="好的。")]]),
            input_content="继续",
            history=build_history(30),
            context=context_pipeline(
                context_window=_TIGHT_WINDOW,
                trigger_ratio=0.75,
                keep_recent_turns=3,
                summarizer=broken,
            ),
        )
    ]
    types = [e.type for e in events]

    compacted = next(e for e in events if e.type is EventType.CONTEXT_COMPACTED)
    assert compacted.data["degraded"] is True
    assert types[-1] is EventType.RUN_FINISHED, "摘要失败把整轮弄挂了"


async def test_thinking_blocks_excluded_from_summary() -> None:
    history = build_history(30)
    history.insert(
        4, AIMessage(content=[{"type": "thinking", "thinking": "内部推理"}], id="think1")
    )

    summarizer = RecordingSummarizer()
    middleware = context_pipeline(
        context_window=_TIGHT_WINDOW, trigger_ratio=0.75, keep_recent_turns=3, summarizer=summarizer
    )
    await middleware.abefore_model({"messages": history})

    sent = summarizer.calls[0]
    assert not any(m.id == "think1" for m in sent), "thinking 被送去摘要了"


async def test_short_history_is_untouched() -> None:
    middleware = context_pipeline(
        context_window=1_000_000,
        trigger_ratio=0.75,
        keep_recent_turns=3,
        summarizer=RecordingSummarizer(),
    )
    assert await middleware.abefore_model({"messages": build_history(2)}) is None


async def test_disabled_compaction_leaves_only_offload_and_reminders() -> None:
    from atlas_agent.executor.context_manager import ContextManager

    class _Thread:
        created_by_uuid = None

    class _Segment:
        spec = _spec(compaction=CompactionSpec(enabled=False))
        thread = _Thread()

    from atlas_engine.runtime.context import ContextPorts
    from atlas_engine.runtime.context import context_pipeline as pipeline_for

    settings = Settings()
    manager = ContextManager(None, settings, None)  # type: ignore[arg-type]
    assert await manager._limits_for(_Segment(), workspace=None) is None  # type: ignore[arg-type]
    middleware = pipeline_for(
        _Segment.spec,
        ContextPorts(
            offload_store=None,
            result_limit_tokens=settings.context_result_limit_tokens,
            batch_cap_tokens=settings.context_batch_cap_tokens,
        ),
    )
    assert middleware._budget is None and middleware._compactor is None
    assert middleware._offloader is not None
    assert await middleware.abefore_model({"messages": build_history(30)}) is None


def _limits_segment(model: str, entry: Any = None) -> Any:
    from atlas_agent.executor.run_models import RunModels
    from atlas_agent.providers.llm.model_platform import ModelEndpoint

    class _Segment:
        spec = _spec(model=ModelSpec(model=model, max_output_tokens=16_384))
        models = RunModels(ModelEndpoint("http://gw", "k"), {model: entry} if entry else {})

    return _Segment()


async def test_unregistered_window_falls_back_instead_of_disabling_compaction() -> None:
    from atlas_agent.db.session import get_sessionmaker
    from atlas_agent.executor.context_manager import ContextManager

    settings = Settings(context_window_fallback=100_000)
    manager = ContextManager(get_sessionmaker(), settings, None)  # type: ignore[arg-type]
    limits = await manager._limits(_limits_segment("no-such-model"))  # type: ignore[arg-type]
    assert limits == (100_000, 16_384, True)


async def test_registered_window_without_max_output_is_used() -> None:
    from atlas_agent.executor.context_manager import ContextManager
    from atlas_agent.providers.llm.model_platform import PlatformModel

    entry = PlatformModel("MiniMax-M3", "MiniMax-M3", "minimax", max_input_tokens=1_000_000)
    manager = ContextManager(None, Settings(), None)  # type: ignore[arg-type]
    limits = await manager._limits(_limits_segment("MiniMax-M3", entry))  # type: ignore[arg-type]
    assert limits == (1_000_000, 16_384, False)


def test_assumed_window_is_reported_with_the_usage() -> None:
    from atlas_engine.runtime.context import ContextLimits, ContextPorts
    from atlas_engine.runtime.context import context_pipeline as pipeline_for

    ports = ContextPorts(
        offload_store=None,
        result_limit_tokens=32_000,
        batch_cap_tokens=80_000,
        limits=ContextLimits(
            window=128_000, model_max_output=16_384, summarizer=None, window_assumed=True
        ),
    )
    middleware = pipeline_for(_spec(), ports)
    assert middleware._budget is not None and middleware._budget.window_assumed
    assert middleware._compactor is not None


def _searches(name: str, n: int) -> list[BaseMessage]:
    out: list[BaseMessage] = []
    for i in range(n):
        out.append(AIMessage(content="", tool_calls=[{"id": f"s{i}", "name": name, "args": {}}]))
        out.append(ToolMessage(content="结果" * 500, tool_call_id=f"s{i}", id=f"r{i}"))
    return [*out, AIMessage(content="好的")]


def test_read_only_external_tools_are_cleared_like_builtin_ones() -> None:
    from atlas_engine.runtime.context import ContextLimits, ContextPorts
    from atlas_engine.runtime.context import context_pipeline as pipeline_for

    ports = ContextPorts(
        offload_store=None,
        result_limit_tokens=32_000,
        batch_cap_tokens=80_000,
        limits=ContextLimits(window=1_000_000, model_max_output=16_384, summarizer=None),
    )
    middleware = pipeline_for(_spec(), ports, regenerable={"serpapi__google_search"})
    assert middleware._clearing is not None
    cleared = middleware._clearing.plan(_searches("serpapi__google_search", 7))
    assert [m.id for m in cleared] == ["r0", "r1"]
    assert "重新调用 serpapi__google_search" in str(cleared[0].content)
    assert middleware._clearing.plan(_searches("crm__create_ticket", 7)) == []


def test_assembly_treats_read_only_tools_as_regenerable(monkeypatch: pytest.MonkeyPatch) -> None:
    from atlas_engine.contracts.tools import ToolSpec
    from atlas_engine.runtime import assemble
    from atlas_engine.runtime.context import ContextPorts

    async def call(**_: Any) -> str:
        return ""

    def spec(name: str, **annotations: Any) -> ToolSpec:
        return ToolSpec(name, "d", {"type": "object"}, call, annotations=annotations)

    seen: dict[str, Any] = {}
    real = assemble.context_pipeline

    def spy(*args: Any, **kwargs: Any) -> Any:
        seen.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(assemble, "context_pipeline", spy)
    assemble.GraphBuilder.build(
        _spec(),
        assemble.Capabilities(
            model=TurnModel(scripts=[]),
            tools=[
                spec("serpapi__google_search", readOnlyHint=True),
                spec("crm__create"),
                spec("wiki__read", readOnlyHint=True),
            ],
            context=ContextPorts(offload_store=None, result_limit_tokens=1, batch_cap_tokens=1),
        ),
    )
    assert seen["regenerable"] == {"serpapi__google_search", "wiki__read"}


async def test_nothing_to_compact_when_recent_turns_alone_exceed_window() -> None:
    summarizer = RecordingSummarizer()
    middleware = context_pipeline(
        context_window=200,
        trigger_ratio=0.75,
        keep_recent_turns=3,
        summarizer=summarizer,
    )
    assert await middleware.abefore_model({"messages": build_history(2)}) is None
    assert summarizer.calls == []


def test_estimate_counts_tool_payloads() -> None:
    plain = [AIMessage(content="短")]
    with_tool = [ToolMessage(content=_BULK, tool_call_id="x", name="lookup")]
    assert estimate_tokens(with_tool) > estimate_tokens(plain) * 50


def test_summary_message_is_marked() -> None:
    assert SUMMARY_PREFIX.startswith("【")
