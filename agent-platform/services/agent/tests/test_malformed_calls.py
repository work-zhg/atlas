from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import uuid4

import pytest
from atlas_engine.contracts.events import EventType, TraceEvent
from atlas_engine.contracts.spec import AgentSpec, LimitSpec, ModelSpec
from atlas_engine.runtime.messages import Transcript, history_messages
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    ToolMessage,
)
from langchain_core.tools import StructuredTool

from tests.graphs import run_agent

from .fakes import TurnModel, tool_spec

BAD = '{"query": "上周的" "订单"}'
RAN: list[str] = []


def _search(query: str = "") -> str:
    RAN.append(query)
    return f"查到：{query}"


SEARCH = tool_spec(StructuredTool.from_function(_search, name="search", description="查"))


def _calls(*calls: tuple[str, str], stop_reason: str = "tool_use") -> list[AIMessageChunk]:
    return [
        AIMessageChunk(
            content=[
                {"type": "tool_use", "id": call_id, "name": "search", "input": {}, "index": index}
            ],
            tool_call_chunks=[{"name": "search", "args": args, "id": call_id, "index": index}],
        )
        for index, (call_id, args) in enumerate(calls)
    ] + [AIMessageChunk(content="", response_metadata={"stop_reason": stop_reason})]


@pytest.fixture(autouse=True)
def _reset() -> None:
    RAN.clear()


async def _run(
    model: TurnModel, *, max_steps: int = 10, history: Sequence[BaseMessage] = ()
) -> tuple[list[TraceEvent], list[BaseMessage]]:
    transcript = Transcript()
    spec = AgentSpec(
        slug="finder",
        name="查询助理",
        system_prompt="p",
        model=ModelSpec(model="claude-sonnet-5"),
        limits=LimitSpec(timeout_s=20, max_steps=max_steps),
    )
    events = [
        e
        async for e in run_agent(
            spec,
            model,
            run_id=uuid4(),
            input_content="查订单",
            history=history,
            transcript=transcript,
            extra_tools=[SEARCH],
        )
    ]
    return events, history_messages(transcript.remaining_rows())


def _unanswered(messages: list[BaseMessage]) -> tuple[set[str], set[str]]:
    asked: set[str] = set()
    for message in messages:
        if not isinstance(message, AIMessage):
            continue
        asked |= {str(c["id"]) for c in (*message.tool_calls, *message.invalid_tool_calls)}
        asked |= {
            str(b["id"])
            for b in message.content
            if isinstance(b, dict) and b.get("type") == "tool_use"
        }
    answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    return asked - answered, answered - asked


def _call_ids(messages: list[BaseMessage]) -> list[str]:
    return [
        str(call["id"])
        for message in messages
        if isinstance(message, AIMessage)
        for call in (*message.tool_calls, *message.invalid_tool_calls)
    ]


def _of(events: list[TraceEvent], kind: EventType) -> list[dict[str, Any]]:
    return [e.data for e in events if e.type is kind]


async def test_a_malformed_call_next_to_a_good_one_is_answered_with_an_error() -> None:
    model = TurnModel(
        scripts=[
            _calls(("bad", BAD), ("good", '{"query": "库存"}')),
            [AIMessageChunk(content="查好了")],
        ]
    )
    before = [HumanMessage(content="上一轮问题"), AIMessage(content="上一轮回答")]
    events, stored = await _run(model, history=before)

    assert events[-1].type is EventType.RUN_FINISHED
    assert RAN == ["库存"], "坏参数的那个不能执行"
    assert _unanswered(model.seen[1]) == (set(), set()), "没有结果的 tool_use 会让下一次调用 400"
    assert sorted(_call_ids(model.seen[1])) == ["bad", "good"], "同一个调用不能发两遍"
    [failed] = _of(events, EventType.TOOL_FAILED)
    assert failed["call_id"] == "bad" and "JSON" in failed["result"]
    assert [d["call_id"] for d in _of(events, EventType.TOOL_STARTED)] == ["good", "bad"]
    assert _unanswered(stored) == (set(), set()), "落库的历史也要成对"
    assert [m.type for m in stored] == ["ai", "tool", "tool", "ai"], "以前的消息不能再存一遍"


async def test_the_model_gets_another_try_when_its_only_call_was_malformed() -> None:
    model = TurnModel(
        scripts=[
            _calls(("bad", BAD)),
            _calls(("again", '{"query": "上周的订单"}')),
            [AIMessageChunk(content="查好了")],
        ]
    )
    events, stored = await _run(model)

    assert events[-1].type is EventType.RUN_FINISHED
    assert model.call_count == 3
    assert RAN == ["上周的订单"]
    assert _of(events, EventType.MESSAGE_COMPLETED)[-1]["content"][-1]["text"] == "查好了"
    assert _unanswered(stored) == (set(), set())


async def test_a_reply_cut_off_at_the_output_limit_is_still_reported_as_truncated() -> None:
    model = TurnModel(scripts=[_calls(("bad", BAD), stop_reason="max_tokens")])
    events, _ = await _run(model)
    assert events[-1].type is EventType.RUN_FAILED
    assert events[-1].data["error_kind"] == "model_output_truncated"
    assert model.call_count == 1


async def test_a_model_that_never_gets_it_right_stops_at_the_step_limit() -> None:
    model = TurnModel(scripts=[_calls(("bad", BAD))])
    events, _ = await _run(model, max_steps=3)
    assert events[-1].type is EventType.RUN_FAILED
    assert model.call_count == 3
