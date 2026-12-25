from __future__ import annotations

import json

from langchain_core.messages import AIMessageChunk, HumanMessage

from .fakes import TurnModel, tool_call_chunk
from .graphs import build_graph

OLD = [{"content": "查资料", "status": "completed"}, {"content": "写报告", "status": "in_progress"}]
NEW = [{"content": "查资料", "status": "completed"}, {"content": "写报告", "status": "completed"}]


def _resumed() -> dict:
    return {"messages": [HumanMessage(content="写份报告")], "todos": OLD}


def _spec() -> object:
    from atlas_engine.contracts.spec import AgentSpec, LimitSpec, ModelSpec

    return AgentSpec(
        slug="todo",
        name="待办",
        system_prompt="p",
        model=ModelSpec(model="claude-sonnet-5"),
        tool_names=("write_todos",),
        limits=LimitSpec(timeout_s=30),
    )


async def _final_state(graph: object, graph_input: dict) -> dict:
    final: dict = {}
    async for mode, chunk in graph.astream(graph_input, stream_mode=["messages", "values"]):  # type: ignore[attr-defined]
        if mode == "values":
            final = chunk
    return final


def test_todos_is_part_of_the_graph_input_schema() -> None:
    graph = build_graph(_spec(), TurnModel(scripts=[[AIMessageChunk(content="好")]]))
    assert "todos" in graph.get_input_jsonschema()["properties"]


async def test_todos_from_input_survive_when_the_model_does_not_rewrite_them() -> None:
    graph = build_graph(_spec(), TurnModel(scripts=[[AIMessageChunk(content="继续写")]]))

    final = await _final_state(graph, _resumed())

    assert final["todos"] == OLD


async def test_write_todos_replaces_the_list_passed_in() -> None:
    args = json.dumps({"todos": NEW}, ensure_ascii=False)
    model = TurnModel(
        scripts=[[tool_call_chunk("write_todos", args, "c1")], [AIMessageChunk(content="写完了")]]
    )
    graph = build_graph(_spec(), model)

    final = await _final_state(graph, _resumed())

    assert final["todos"] == NEW
