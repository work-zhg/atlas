from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_engine.contracts import InvalidSpec
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import AgentSpec, LimitSpec, ModelSpec, SubAgentSpec
from atlas_engine.runtime.tool_registry import TOOL_REGISTRY
from langchain_core.messages import AIMessageChunk
from langchain_core.tools import StructuredTool

from .fakes import Spawner, TurnModel, tool_call_chunk, tool_spec
from .graphs import build_graph, run_to_end

RUN_ID = UUID("55555555-5555-5555-5555-555555555555")

RESEARCHER = SubAgentSpec(
    name="researcher",
    description="做调研",
    system_prompt="你是研究员。",
    model=ModelSpec(model="claude-sonnet-5"),
)


def _spec(**over: Any) -> AgentSpec:
    base: dict[str, Any] = {
        "slug": "delegator",
        "name": "委派者",
        "system_prompt": "你会委派任务。",
        "model": ModelSpec(model="claude-sonnet-5"),
        "tool_names": ("task",),
        "subagents": (RESEARCHER,),
        "limits": LimitSpec(timeout_s=30),
    }
    base.update(over)
    return AgentSpec(**base)


def _delegating_parent() -> TurnModel:
    return TurnModel(
        scripts=[
            [
                tool_call_chunk(
                    "task",
                    '{"description":"查 X","prompt":"查一下 X","subagent_type":"researcher"}',
                    "call_1",
                )
            ],
            [AIMessageChunk(content="子智能体查完了。")],
        ]
    )


async def _collect(spec: AgentSpec, parent: TurnModel, spawner: Spawner, **hook_kw: Any) -> list:
    return await run_to_end(
        spec, parent, run_id=RUN_ID, input_content="帮我查 X", spawner=spawner, **hook_kw
    )


async def test_delegation_emits_subagent_boundary_events() -> None:
    events = await _collect(_spec(), _delegating_parent(), Spawner("X 的结论是 42。"))
    types = [e.type for e in events]

    assert EventType.RUN_FAILED not in types, next(
        e.data for e in events if e.type is EventType.RUN_FAILED
    )
    assert EventType.SUBAGENT_STARTED in types
    assert EventType.SUBAGENT_FINISHED in types

    started = next(e for e in events if e.type is EventType.SUBAGENT_STARTED)
    finished = next(e for e in events if e.type is EventType.SUBAGENT_FINISHED)

    assert started.data["name"] == "researcher"
    assert started.data["task"] == "查一下 X"
    assert started.data["title"] == "查 X"
    assert started.data["subagent_run_id"] == finished.data["subagent_run_id"] == "call_1"


async def test_the_spawner_receives_the_brief() -> None:
    spawner = Spawner()
    await _collect(_spec(), _delegating_parent(), spawner)
    assert spawner.calls == [("researcher", "查一下 X", False)]


async def test_task_is_not_reported_as_plain_tool_call() -> None:
    events = await _collect(_spec(), _delegating_parent(), Spawner())

    tool_names = [
        e.data.get("name")
        for e in events
        if e.type in (EventType.TOOL_STARTED, EventType.TOOL_COMPLETED)
    ]
    assert "task" not in tool_names


async def test_delegation_result_does_not_pollute_main_answer() -> None:
    events = await _collect(_spec(), _delegating_parent(), Spawner("【子智能体的内部输出】"))

    final = [e for e in events if e.type is EventType.MESSAGE_COMPLETED][-1]
    text = final.data["content"][0]["text"]
    assert "子智能体的内部输出" not in text
    assert text == "子智能体查完了。"

    deltas = [e for e in events if e.type is EventType.MESSAGE_DELTA]
    assert all(e.depth == 0 for e in deltas)


async def test_usage_is_summed_across_all_model_calls() -> None:
    usage = {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110}
    parent = TurnModel(
        scripts=[
            [
                tool_call_chunk("task", '{"description":"t","subagent_type":"researcher"}', "c1"),
                AIMessageChunk(content="", usage_metadata=usage),
            ],
            [AIMessageChunk(content="好了", usage_metadata=usage)],
        ]
    )

    events = await _collect(_spec(), parent, Spawner())
    total = sum(e.data["total_tokens"] for e in events if e.type is EventType.USAGE_UPDATED)

    assert total == 220, f"实际 {total}"


def test_subagents_without_spawner_is_a_loud_error() -> None:
    import pytest

    with pytest.raises(InvalidSpec, match="SubAgentSpawner"):
        build_graph(_spec(), _delegating_parent())


def test_task_reported_unsupported_when_no_subagents_configured() -> None:
    assert TOOL_REGISTRY.unsupported(_spec(subagents=())) == ["task"]
    assert TOOL_REGISTRY.unsupported(_spec()) == []


async def test_title_emitted_before_run_finished() -> None:
    async def titler(_text: str) -> dict[str, Any]:
        return {"title": "关于 X 的调研", "degraded": False}

    events = await _collect(_spec(), _delegating_parent(), Spawner(), titler=titler)
    types = [e.type for e in events]

    assert EventType.TITLE_GENERATED in types
    assert types.index(EventType.TITLE_GENERATED) < types.index(EventType.RUN_FINISHED)
    assert types.index(EventType.MESSAGE_COMPLETED) < types.index(EventType.TITLE_GENERATED)


async def test_title_failure_does_not_fail_the_run() -> None:
    async def broken(_text: str) -> dict[str, Any]:
        raise RuntimeError("haiku 挂了")

    events = await _collect(_spec(), _delegating_parent(), Spawner(), titler=broken)
    types = [e.type for e in events]

    assert EventType.TITLE_GENERATED not in types
    assert types[-1] is EventType.RUN_FINISHED


async def test_seq_still_gapless_with_subagents() -> None:
    events = await _collect(_spec(), _delegating_parent(), Spawner())
    seqs = [e.seq for e in events]
    assert seqs == list(range(1, len(seqs) + 1)), f"seq 不连续：{seqs}"


async def test_text_before_a_tool_call_is_a_separate_block() -> None:
    lookup = StructuredTool.from_function(
        func=lambda query: "X 的结论是 42。", name="lookup", description="查资料"
    )
    parent = TurnModel(
        scripts=[
            [
                AIMessageChunk(content="我先委派一下。"),
                tool_call_chunk("lookup", '{"query":"X"}', "c1"),
            ],
            [AIMessageChunk(content="查完了，结论是 42。")],
        ]
    )
    events = await _collect(_spec(), parent, Spawner(), extra_tools=[tool_spec(lookup)])

    completed = next(e for e in events if e.type is EventType.MESSAGE_COMPLETED)
    assert completed.data["content"] == [
        {"type": "text", "text": "我先委派一下。"},
        {"type": "text", "text": "查完了，结论是 42。"},
    ]

    deltas = [e for e in events if e.type is EventType.MESSAGE_DELTA]
    assert {d.data["block"] for d in deltas} == {0, 1}
    assert [d.data["text"] for d in deltas if d.data["block"] == 0] == ["我先委派一下。"]


async def test_a_run_without_tool_calls_stays_one_block() -> None:
    parent = TurnModel(scripts=[[AIMessageChunk(content="直接回答你。")]])
    events = await _collect(_spec(), parent, Spawner())
    completed = next(e for e in events if e.type is EventType.MESSAGE_COMPLETED)
    assert completed.data["content"] == [{"type": "text", "text": "直接回答你。"}]
