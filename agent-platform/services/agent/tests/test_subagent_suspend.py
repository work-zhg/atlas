from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from atlas_engine.contracts import ApprovalState
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.messages import KIND_TOOL_RESULT
from atlas_engine.contracts.spec import AgentSpec, ApprovalSpec, LimitSpec, ModelSpec, SubAgentSpec
from atlas_engine.kernel.middleware.approval import approval_id_for
from atlas_engine.runtime.messages import Transcript, to_storage
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage

from .fakes import Spawner, TurnModel, tool_call_chunk
from .graphs import run_agent as run
from .graphs import run_to_end

RUN_ID = UUID("66666666-6666-6666-6666-666666666666")

RESEARCHER = SubAgentSpec(
    name="researcher",
    description="做调研",
    system_prompt="你是研究员。",
    model=ModelSpec(model="claude-sonnet-5"),
)


def _spec(**over: Any) -> AgentSpec:
    base: dict[str, Any] = {
        "slug": "delegator",
        "name": "派活的",
        "system_prompt": "你会派 SubAgent。",
        "model": ModelSpec(model="claude-sonnet-5"),
        "tool_names": ("task",),
        "subagents": (RESEARCHER,),
        "limits": LimitSpec(timeout_s=30),
    }
    base.update(over)
    return AgentSpec(**base)


def _task(call_id: str, name: str = "researcher", brief: str = "查一下 X") -> AIMessageChunk:
    args = json.dumps({"description": brief, "subagent_type": name}, ensure_ascii=False)
    return tool_call_chunk("task", args, call_id)


def _parent() -> TurnModel:
    return TurnModel(scripts=[[_task("call_1")], [AIMessageChunk(content="子智能体查完了。")]])


async def _segment(spec: AgentSpec, model: TurnModel, spawner: Any, **kw: Any) -> list:
    kw.setdefault("input_content", "帮我查 X")
    return [e async for e in run(spec, run_id=RUN_ID, model=model, spawner=spawner, **kw)]


async def test_spawning_stops_the_segment_before_the_next_model_call() -> None:
    parent = _parent()
    events = await _segment(_spec(), parent, Spawner())

    assert parent.call_count == 1, "挂起之后不该再有模型调用"
    assert events[-1].type is EventType.RUN_SUSPENDED
    assert EventType.RUN_FAILED not in [e.type for e in events]


async def test_the_suspension_records_which_call_waits_on_which_sub_run() -> None:
    transcript = Transcript()
    events = await _segment(_spec(), _parent(), Spawner(), transcript=transcript)

    ai = [m for m in transcript.messages if isinstance(m, AIMessage) and m.tool_calls]
    assert len(ai) == 1 and ai[0].tool_calls[0]["id"] == "call_1"
    assert not [m for m in transcript.messages if isinstance(m, ToolMessage)]
    assert events[-1].data["waiting_on"] == [
        {"tool_call_id": "call_1", "reason": "subagent", "token": "sub-1"}
    ]


async def test_the_card_stays_running_until_the_conclusion_arrives() -> None:
    first = await _segment(_spec(), _parent(), Spawner())
    types = [e.type for e in first]
    assert EventType.SUBAGENT_STARTED in types
    assert EventType.SUBAGENT_FINISHED not in types

    events = await run_to_end(
        _spec(), _parent(), run_id=RUN_ID, input_content="帮我查 X", spawner=Spawner("42")
    )
    finished = next(e for e in events if e.type is EventType.SUBAGENT_FINISHED)
    assert finished.data["result"] == "42"
    assert not finished.data["failed"]


async def test_no_internal_marker_reaches_the_event_stream() -> None:
    events = await run_to_end(
        _spec(), _parent(), run_id=RUN_ID, input_content="帮我查 X", spawner=Spawner()
    )
    blob = json.dumps([e.data for e in events], ensure_ascii=False, default=str)
    assert "__ATLAS_" not in blob


async def test_the_waiting_call_is_stored_dangling() -> None:
    transcript = Transcript()
    await _segment(_spec(), _parent(), Spawner(), transcript=transcript)

    def pairs(stored: list[Any]) -> tuple[list[str], list[str]]:
        uses = [b["id"] for s in stored for b in s.content if b.get("type") == "tool_use"]
        results = [
            b["tool_use_id"] for s in stored for b in s.content if b.get("type") == "tool_result"
        ]
        return uses, results

    assert pairs(to_storage(transcript.messages, waiting={"call_1"})) == (["call_1"], [])
    sealed = to_storage(transcript.messages)
    assert pairs(sealed) == (["call_1"], ["call_1"])
    assert sealed[-1].kind == KIND_TOOL_RESULT


async def test_resume_fills_the_conclusion_without_spawning_again() -> None:
    spawner = Spawner("X 的结论是 42。")
    model = TurnModel(scripts=[[AIMessageChunk(content="子智能体说是 42。")]])
    history = [
        HumanMessage(content="帮我查 X"),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "call_1",
                    "name": "task",
                    "args": {"description": "查一下 X", "subagent_type": "researcher"},
                }
            ],
        ),
    ]
    transcript = Transcript()
    events = await _segment(
        _spec(),
        model,
        spawner,
        transcript=transcript,
        history=history,
        input_content=None,
        resume=True,
        waiting_on={"call_1": {"reason": "subagent", "token": "sub-9"}},
        decisions={"sub-9": "X 的结论是 42。"},
    )

    assert spawner.calls == [], "续跑时又起了一个子 run"
    assert model.call_count == 1
    assert events[-1].type is EventType.RUN_FINISHED
    results = [m for m in transcript.messages if isinstance(m, ToolMessage)]
    assert [(m.tool_call_id, m.content) for m in results] == [("call_1", "X 的结论是 42。")]


async def test_resume_does_not_re_append_the_user_question() -> None:
    seen: list[list[Any]] = []

    class Recorder(TurnModel):
        async def _astream(self, messages, *args, **kwargs):  # type: ignore[no-untyped-def]
            seen.append(list(messages))
            async for chunk in super()._astream(messages, *args, **kwargs):
                yield chunk

    model = Recorder(scripts=[[AIMessageChunk(content="结论是 42。")]])
    history = [AIMessage(content=[{"type": "text", "text": "我去查一下"}])]
    await _segment(_spec(), model, Spawner(), history=history, input_content=None, resume=True)

    assert seen, "模型应当被调用"
    assert [m for m in seen[0] if m.type == "human"] == [], "resume 不该再塞一条用户消息"


async def test_a_finished_sibling_is_not_spawned_again_on_resume() -> None:
    spawner = Spawner("结论")
    parent = TurnModel(
        scripts=[[_task("c1", name="nobody"), _task("c2")], [AIMessageChunk(content="好了。")]]
    )
    events = await run_to_end(
        _spec(), parent, run_id=RUN_ID, input_content="派两个", spawner=spawner
    )

    assert spawner.calls == [("researcher", "查一下 X", False)]
    finished = [e for e in events if e.type is EventType.SUBAGENT_FINISHED]
    assert sorted(e.data["subagent_run_id"] for e in finished) == ["c1", "c2"]
    assert next(e for e in finished if e.data["subagent_run_id"] == "c1").data["failed"]
    assert events[-1].type is EventType.RUN_FINISHED


async def test_an_unknown_subagent_fails_on_the_spot_without_suspending() -> None:
    spawner = Spawner()
    parent = TurnModel(
        scripts=[[_task("c1", name="nobody")], [AIMessageChunk(content="那我自己来。")]]
    )
    events = await _segment(_spec(), parent, spawner)

    assert spawner.calls == []
    assert parent.call_count == 2
    finished = next(e for e in events if e.type is EventType.SUBAGENT_FINISHED)
    assert finished.data["failed"] and "不存在" in finished.data["result"]
    assert events[-1].type is EventType.RUN_FINISHED


async def test_a_rejected_spawn_is_a_failed_tool_result_not_a_failed_run() -> None:
    spawner = Spawner(error=RuntimeError("这一轮已派出 6 个 SubAgent，达到上限 6"))
    parent = TurnModel(scripts=[[_task("c1")], [AIMessageChunk(content="那我自己来。")]])
    events = await _segment(_spec(), parent, spawner)

    finished = next(e for e in events if e.type is EventType.SUBAGENT_FINISHED)
    assert finished.data["failed"] and "达到上限" in finished.data["result"]
    assert events[-1].type is EventType.RUN_FINISHED


class ScriptedGate:
    def __init__(self, state: ApprovalState) -> None:
        self.state = state
        self.asked = 0

    async def check(
        self, *, approval_id: str, tool_name: str, args: dict[str, Any], **_: Any
    ) -> ApprovalState:
        self.asked += 1
        return self.state


async def test_a_guarded_task_is_approved_before_the_sub_run_starts() -> None:
    spec = _spec(approval=ApprovalSpec(default_mode="manual", allowed_modes=("manual",)))
    spawner = Spawner()
    parent = _parent()

    first = await _segment(
        spec, parent, spawner, approvals=ScriptedGate("pending"), approval_mode="manual"
    )
    assert spawner.calls == []
    token = approval_id_for(str(RUN_ID), "call_1")
    assert first[-1].data["waiting_on"] == [
        {"tool_call_id": "call_1", "reason": "approval", "token": token}
    ]

    history = [
        HumanMessage(content="帮我查 X"),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "call_1",
                    "name": "task",
                    "args": {"description": "查一下 X", "subagent_type": "researcher"},
                }
            ],
        ),
    ]
    second = await _segment(
        spec,
        parent,
        spawner,
        approvals=ScriptedGate("pending"),
        history=history,
        input_content=None,
        resume=True,
        waiting_on={"call_1": {"reason": "approval", "token": token}},
        decisions={token: {"status": "approved"}},
        approval_mode="manual",
    )
    assert spawner.calls == [("researcher", "查一下 X", False)]
    assert spawner.modes == ["manual"]
    assert second[-1].type is EventType.RUN_SUSPENDED
    assert second[-1].data["waiting_on"] == [
        {"tool_call_id": "call_1", "reason": "subagent", "token": "sub-1"}
    ]
