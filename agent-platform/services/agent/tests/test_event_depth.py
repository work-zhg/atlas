from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_engine.contracts.events import EventFactory, EventType
from atlas_engine.contracts.spec import AgentSpec, LimitSpec, ModelSpec
from langchain_core.messages import AIMessageChunk

from .fakes import TurnModel, text_model
from .graphs import run_agent as run

RUN_ID = UUID("77777777-7777-7777-7777-777777777777")


def _spec(**over: Any) -> AgentSpec:
    base: dict[str, Any] = {
        "slug": "worker",
        "name": "工人",
        "system_prompt": "你干活。",
        "model": ModelSpec(model="claude-sonnet-5"),
        "tool_names": (),
        "limits": LimitSpec(timeout_s=30),
    }
    base.update(over)
    return AgentSpec(**base)


async def _collect(*, base_depth: int, model: Any = None) -> list:
    return [
        e
        async for e in run(
            _spec(),
            model or text_model("干完了"),
            run_id=RUN_ID,
            input_content="干活",
            base_depth=base_depth,
        )
    ]


def _utc():
    from datetime import UTC, datetime

    return datetime.now(UTC)


def test_base_depth_is_added_to_every_event() -> None:
    factory = EventFactory(RUN_ID, _utc, base_depth=1)
    assert factory.make(EventType.RUN_STARTED).depth == 1
    assert factory.make(EventType.MESSAGE_DELTA, {"text": "x"}).depth == 1


def test_local_depth_stacks_on_top_of_base_depth() -> None:
    factory = EventFactory(RUN_ID, _utc, base_depth=1)
    assert factory.make(EventType.TOOL_STARTED, {}, 1).depth == 2


def test_main_run_events_stay_at_zero() -> None:
    factory = EventFactory(RUN_ID, _utc)
    assert factory.make(EventType.RUN_STARTED).depth == 0


async def test_a_sub_run_marks_all_its_events(fake_model_ok=None) -> None:
    events = await _collect(base_depth=1)
    assert events, "应当有事件"
    assert all(e.depth == 1 for e in events), [(e.type, e.depth) for e in events if e.depth != 1]


async def test_a_main_run_marks_nothing() -> None:
    events = await _collect(base_depth=0)
    assert all(e.depth == 0 for e in events)


async def test_sub_run_text_is_not_dropped() -> None:
    events = await _collect(base_depth=1, model=text_model("子智能体的结论"))

    deltas = [e for e in events if e.type is EventType.MESSAGE_DELTA]
    assert deltas, "子 run 的 message.delta 被丢掉了"
    assert all(e.depth == 1 for e in deltas)

    completed = next(e for e in events if e.type is EventType.MESSAGE_COMPLETED)
    text = "".join(b.get("text", "") for b in completed.data["content"])
    assert text == "子智能体的结论"


async def test_sub_run_tool_calls_are_not_dropped() -> None:
    from .fakes import tool_call_chunk

    model = TurnModel(
        scripts=[
            [tool_call_chunk("write_todos", '{"todos":[]}', "t1")],
            [AIMessageChunk(content="好了")],
        ]
    )
    events = await _collect(base_depth=1, model=model)

    tool_events = [
        e for e in events if e.type in (EventType.TOOL_STARTED, EventType.TOOL_COMPLETED)
    ]
    assert tool_events, "子 run 的工具事件被丢掉了"
    assert all(e.depth == 1 for e in tool_events)
