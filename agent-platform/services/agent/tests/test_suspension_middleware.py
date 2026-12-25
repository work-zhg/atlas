from __future__ import annotations

from typing import Any

import pytest
from atlas_engine.contracts import ApprovalState, ToolEffect, merge_waits
from atlas_engine.kernel.middleware.approval import REJECTED_RESULT, approval_id_for
from atlas_engine.kernel.middleware.permission import PermissionMiddleware
from atlas_engine.kernel.middleware.suspension import SuspensionMiddleware, release_wait
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.types import Command

from .fakes import TurnModel, tool_call_chunk


def _call(call_id: str, name: str = "danger") -> dict[str, Any]:
    return {"type": "tool_call", "id": call_id, "name": name, "args": {"path": "/tmp/x"}}


def _wait(reason: str, token: str) -> dict[str, str]:
    return {"reason": reason, "token": token}


def _decide(
    messages: list[Any],
    waits: dict[str, Any] | None = None,
    decisions: dict[str, str] | None = None,
) -> dict[str, Any] | None:
    state: dict[str, Any] = {"messages": messages}
    if waits is not None:
        state["waiting_on"] = waits
    if decisions is not None:
        state["decisions"] = decisions
    return SuspensionMiddleware().before_model(state, None)


_DANGLING = [HumanMessage(content="删掉它"), AIMessage(content="", tool_calls=[_call("c1")])]


def test_no_waits_flows_to_the_model() -> None:
    assert _decide([HumanMessage(content="你好")]) is None


@pytest.mark.parametrize("reason", ["approval", "subagent"])
def test_waits_without_results_jump_to_end(reason: str) -> None:
    assert _decide(_DANGLING, {"c1": _wait(reason, "t1")}) == {"jump_to": "end"}


def test_a_settled_wait_jumps_to_tools() -> None:
    out = _decide(_DANGLING, {"c1": _wait("approval", "ap-1")}, {"ap-1": "approved"})
    assert out == {"jump_to": "tools"}


def test_one_settled_wait_is_enough_to_go_to_tools() -> None:
    ai = AIMessage(content="", tool_calls=[_call("c1"), _call("c2", "task")])
    waits = {"c1": _wait("approval", "ap-1"), "c2": _wait("subagent", "sub-1")}
    assert _decide([ai], waits, {"ap-1": "approved"}) == {"jump_to": "tools"}


def test_results_for_other_tokens_do_not_release() -> None:
    out = _decide(_DANGLING, {"c1": _wait("approval", "ap-1")}, {"ap-other": "approved"})
    assert out == {"jump_to": "end"}


def test_a_dangling_call_outside_waiting_on_is_not_its_business() -> None:
    assert _decide(_DANGLING) is None


def test_merge_waits_deletes_on_none_and_merges_parallel_writes() -> None:
    merged = merge_waits({"a": _wait("approval", "1")}, {"b": _wait("subagent", "2")})
    assert merged == {"a": _wait("approval", "1"), "b": _wait("subagent", "2")}
    assert merge_waits(merged, {"a": None}) == {"b": _wait("subagent", "2")}
    assert merge_waits(None, None) == {}


def test_release_wait_wraps_a_tool_message() -> None:
    msg = ToolMessage(content="ok", tool_call_id="c1")
    out = release_wait(msg, "c1")
    assert out.update == {"messages": [msg], "waiting_on": {"c1": None}}


def test_release_wait_keeps_a_commands_own_update() -> None:
    msg = ToolMessage(content="ok", tool_call_id="c1")
    out = release_wait(Command(update={"messages": [msg], "todos": [1]}), "c1")
    assert out.update == {"messages": [msg], "todos": [1], "waiting_on": {"c1": None}}

    listed = release_wait(Command(update=[("messages", [msg])]), "c1")
    assert listed.update == [("waiting_on", {"c1": None}), ("messages", [msg])]


def test_release_wait_lets_a_new_wait_for_the_same_call_win() -> None:
    handover = Command(update={"waiting_on": {"c1": _wait("subagent", "sub-1")}})
    assert release_wait(handover, "c1").update == {"waiting_on": {"c1": _wait("subagent", "sub-1")}}


class ScriptedGate:
    def __init__(self, state: ApprovalState) -> None:
        self.state = state
        self.asked = 0

    async def check(
        self, *, approval_id: str, tool_name: str, args: dict[str, Any], **_: Any
    ) -> ApprovalState:
        self.asked += 1
        return self.state


def _agent(model: TurnModel, gate: ScriptedGate, executed: list[str]) -> Any:
    def danger(path: str) -> str:
        executed.append(path)
        return f"deleted {path}"

    def write(path: str) -> str:
        executed.append(f"write:{path}")
        return f"wrote {path}"

    tools = [
        StructuredTool.from_function(func=danger, name="danger", description="d"),
        StructuredTool.from_function(func=write, name="write", description="w"),
    ]
    return create_agent(
        model,
        tools=tools,
        middleware=[
            SuspensionMiddleware(),
            PermissionMiddleware(
                effects={"danger": ToolEffect.EXTERNAL, "write": ToolEffect.WRITE},
                default_mode="auto",
                gate=gate,
            ),
        ],
    )


async def _final(agent: Any, payload: dict[str, Any]) -> dict[str, Any]:
    final: dict[str, Any] = {}
    async for mode, chunk in agent.astream(payload, stream_mode=["messages", "values"]):
        if mode == "values":
            final = chunk
    return final


def _results(messages: list[Any]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for m in messages:
        if isinstance(m, ToolMessage):
            out.setdefault(m.tool_call_id, []).append(str(m.content))
    return out


TOKEN = approval_id_for("", "c1")


async def test_a_pending_approval_stops_before_the_model_and_leaves_the_call_dangling() -> None:
    executed: list[str] = []
    model = TurnModel(
        scripts=[
            [tool_call_chunk("danger", '{"path":"/tmp/x"}', "c1")],
            [AIMessageChunk(content="x")],
        ]
    )
    final = await _final(
        _agent(model, ScriptedGate("pending"), executed),
        {"messages": [HumanMessage(content="删掉 /tmp/x")]},
    )

    assert executed == []
    assert model.call_count == 1, "挂起之后不该再调模型（它会拿到悬空的调用 → 400）"
    assert _results(final["messages"]) == {}, "挂起时不该写任何 tool 消息"
    assert final["waiting_on"] == {"c1": _wait("approval", TOKEN)}
    assert "decisions" not in final, "decisions 只进不出"


async def test_resume_starts_at_tools_without_a_checkpointer() -> None:
    executed: list[str] = []
    gate = ScriptedGate("pending")
    model = TurnModel(scripts=[[AIMessageChunk(content="收尾：文件已删除。")]])
    final = await _final(
        _agent(model, gate, executed),
        {
            "messages": list(_DANGLING),
            "waiting_on": {"c1": _wait("approval", TOKEN)},
            "decisions": {TOKEN: {"status": "approved"}},
        },
    )

    assert executed == ["/tmp/x"], "被批准的工具没有执行 —— jump_to tools 失败"
    assert _results(final["messages"]) == {"c1": ["deleted /tmp/x"]}
    assert not final.get("waiting_on"), "执行后要从 waiting_on 里删掉，否则来回跳 tools"
    assert model.call_count == 1
    assert gate.asked == 0


async def test_resume_without_waiting_on_is_patched_as_cancelled() -> None:
    executed: list[str] = []
    model = TurnModel(scripts=[[AIMessageChunk(content="好的。")]])
    final = await _final(
        _agent(model, ScriptedGate("approved"), executed), {"messages": list(_DANGLING)}
    )

    assert executed == []
    assert "was cancelled" in _results(final["messages"])["c1"][0]


async def test_a_rejected_decision_does_not_execute() -> None:
    executed: list[str] = []
    model = TurnModel(scripts=[[AIMessageChunk(content="那就不删了。")]])
    final = await _final(
        _agent(model, ScriptedGate("pending"), executed),
        {
            "messages": list(_DANGLING),
            "waiting_on": {"c1": _wait("approval", TOKEN)},
            "decisions": {TOKEN: {"status": "rejected"}},
        },
    )

    assert executed == []
    assert _results(final["messages"]) == {"c1": [REJECTED_RESULT]}
    assert not final.get("waiting_on")


async def test_parallel_batch_only_runs_the_released_call() -> None:
    executed: list[str] = []
    model = TurnModel(scripts=[[AIMessageChunk(content="都完成了。")]])
    history = [
        HumanMessage(content="写文件再运行"),
        AIMessage(content="", tool_calls=[_call("c0", "write"), _call("c1", "danger")]),
        ToolMessage(content="wrote /tmp/x", tool_call_id="c0", name="write", id="tm-c0"),
    ]
    final = await _final(
        _agent(model, ScriptedGate("pending"), executed),
        {
            "messages": history,
            "waiting_on": {"c1": _wait("approval", TOKEN)},
            "decisions": {TOKEN: {"status": "approved"}},
        },
    )

    assert executed == ["/tmp/x"], executed
    assert _results(final["messages"]) == {"c0": ["wrote /tmp/x"], "c1": ["deleted /tmp/x"]}
    assert model.call_count == 1


def test_the_graph_always_has_a_tools_node() -> None:
    from atlas_engine.contracts.spec import AgentSpec, LimitSpec, ModelSpec

    from .graphs import build_graph

    spec = AgentSpec(
        slug="bare",
        name="光板",
        system_prompt="x",
        model=ModelSpec(model="claude-sonnet-5"),
        tool_names=(),
        limits=LimitSpec(),
    )
    graph = build_graph(spec, TurnModel(scripts=[[AIMessageChunk(content="hi")]]))
    assert "tools" in graph.get_graph().nodes
