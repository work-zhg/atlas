from __future__ import annotations

from typing import Any

import pytest
from atlas_engine.contracts.calls import with_own_ids
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import ApprovalSpec, ModelSpec, SubAgentSpec
from atlas_engine.kernel.loop import End
from atlas_engine.runtime import Instruction, JudgePort, JudgeSetup
from harness import MemoryFiles, Outside, Rig, Say, Script, asks, call, reader


def three() -> Say:
    return asks(*(call(name, f"{name}__do") for name in "abc"))


def outside() -> list[Outside]:
    return [Outside(f"{name}__do") for name in "abc"]


async def test_nothing_is_done_before_it_is_allowed() -> None:
    tools = outside()
    rig = Rig(Script(three(), Say("好")), tools=tools)
    await rig.run()
    assert rig.end is End.SUSPENDED and not any(tool.done for tool in tools)
    assert len(rig.of(EventType.APPROVAL_REQUIRED)) == 3
    waiting = rig.of(EventType.RUN_SUSPENDED)[0]["waiting_on"]
    assert [item["tool_call_id"] for item in waiting] == ["a", "b", "c"]


async def test_the_second_approval_waits_for_the_first() -> None:
    tools = outside()
    rig = Rig(Script(three(), Say("好")), tools=tools)
    await rig.run()
    rig.decide("b", status="approved")
    await rig.run()
    assert rig.end is End.SUSPENDED and not any(tool.done for tool in tools)
    rig.decide("a", status="approved")
    await rig.run()
    assert rig.end is End.SUSPENDED and [len(tool.done) for tool in tools] == [1, 1, 0]
    rig.decide("c", status="rejected", feedback="发给别人")
    await rig.run()
    assert rig.end is End.FINISHED and [len(tool.done) for tool in tools] == [1, 1, 0]
    assert rig.outcomes() == {"a": "done", "b": "done", "c": "not_run"}
    assert "发给别人" in rig.results()["c"][1]
    assert len(rig.gate.asked) == 3


async def test_a_refused_change_holds_back_the_ones_after_it() -> None:
    tools = outside()
    rig = Rig(Script(three(), Say("好")), tools=tools)
    await rig.run()
    rig.decide("a", status="rejected")
    await rig.run()
    assert rig.end is End.FINISHED and not any(tool.done for tool in tools)
    assert rig.outcomes() == {"a": "not_run", "b": "not_run", "c": "not_run"}
    assert len(rig.gate.withdrawn) == 2


async def test_an_approved_tool_that_is_gone_is_not_run() -> None:
    tools = outside()
    rig = Rig(Script(three(), Say("好")), tools=tools)
    await rig.run()
    rig.tools = tools[1:]
    for name in "abc":
        rig.decide(name, status="approved")
    await rig.run()
    assert rig.end is End.FINISHED and not tools[0].done
    assert rig.outcomes()["a"] == "not_run"


async def test_a_broken_gate_lets_nothing_through() -> None:
    tools = outside()
    rig = Rig(Script(three(), Say("好")), tools=tools)
    rig.gate.broken = True
    await rig.run()
    assert rig.end is End.FINISHED and not any(tool.done for tool in tools)
    assert "审批系统故障" in rig.results()["a"][1]


async def test_a_plan_is_approved_then_carried_out() -> None:
    files = MemoryFiles()
    rig = Rig(
        Script(
            asks(call("early", "write_file", file_path="a.md", content="x")),
            asks(call("plan", "exit_plan_mode", plan="先写 a.md")),
            asks(call("write", "write_file", file_path="a.md", content="x")),
            Say("好"),
        ),
        files=files,
        mode="plan",
    )
    await rig.run()
    assert rig.end is End.SUSPENDED and not files.files
    assert "规划模式" in rig.results()["early"][1]
    first = rig.model.requests[0]
    assert "【当前为规划模式】" in str(first.entries)
    rig.decide("plan", status="approved", mode="auto")
    await rig.run()
    assert rig.end is End.FINISHED and files.files == {"/a.md": "x"}
    assert rig.of(EventType.AGENT_MODE)[0]["effective"] == "auto"
    assert "已经退出规划模式" in str(rig.model.requests[-1].entries)
    assert rig.model.requests[-1].system == first.system


async def test_manual_mode_asks_before_writing() -> None:
    rig = Rig(
        Script(asks(call("w", "write_file", file_path="a.md", content="x")), Say("好")),
        files=MemoryFiles(),
        mode="manual",
    )
    await rig.run()
    assert rig.end is End.SUSPENDED


QUESTION = {
    "question": "用哪种颜色？",
    "header": "颜色",
    "options": [{"label": "红", "description": "红色"}, {"label": "蓝", "description": "蓝色"}],
}


async def test_a_question_waits_for_the_person() -> None:
    rig = Rig(Script(asks(call("q", "ask_user_question", questions=[QUESTION])), Say("好")))
    await rig.run()
    assert rig.end is End.SUSPENDED
    asked = rig.of(EventType.APPROVAL_REQUIRED)[0]
    assert asked["approval_kind"] == "question"
    rig.decide("q", status="approved", answers=[{"selected": ["蓝"], "other": None, "by": "user"}])
    await rig.run()
    assert rig.end is End.FINISHED and "蓝" in rig.results()["q"][1]


def judged(*answers: str, by: str = "帮我发邮件") -> tuple[JudgePort, Script]:
    model = Script(*(Say(answer) for answer in answers))

    async def setup() -> JudgeSetup:
        return JudgeSetup(model, [Instruction("user", by)])

    return JudgePort(setup, timeout_s=5), model


async def test_the_judge_lets_through_what_the_user_asked_for() -> None:
    send = Outside()
    rig = Rig(Script(asks(call("a", "mail__send", n=1)), Say("好")), tools=[send])
    rig.caps["judge"], _ = judged("ALLOW")
    await rig.run()
    assert rig.end is End.FINISHED and len(send.done) == 1


async def test_the_judge_stops_what_nobody_asked_for() -> None:
    send = Outside()
    rig = Rig(Script(asks(call("a", "mail__send", n=1)), Say("好")), tools=[send])
    verdict = '{"block": true, "rule": "越权的外部写操作", "reason": "没有要求发邮件"}'
    rig.caps["judge"], model = judged("BLOCK", verdict)
    await rig.run()
    assert not send.done and rig.outcomes() == {"a": "not_run"}
    failed = rig.of(EventType.TOOL_FAILED)[0]
    assert failed["error_kind"] == "auto_mode_denied" and "没有要求" in failed["denied_reason"]
    assert len(model.requests) == 2


async def test_a_broken_judge_falls_back_to_asking() -> None:
    send = Outside()
    rig = Rig(Script(asks(call("a", "mail__send", n=1)), Say("好")), tools=[send])
    rig.caps["judge"], _ = judged()
    rig.caps["judge"] = JudgePort(_broken, timeout_s=5)
    await rig.run()
    assert rig.end is End.SUSPENDED and not send.done


async def _broken() -> Any:
    raise RuntimeError("判断器的模型没有了")


SUBS = (
    SubAgentSpec("查资料", "只查", "你查资料", ModelSpec("demo"), session_mode="ephemeral"),
    SubAgentSpec("写稿", "只写", "你写稿", ModelSpec("demo")),
)


def hands(id_: str, name: str) -> tuple[str, str, Any]:
    return call(id_, "task", description="干活", prompt=f"{id_} 的任务书", subagent_type=name)


def boss(*steps: Any, **about: Any) -> Rig:
    rig = Rig(Script(*steps), **about)
    rig.spec["subagents"] = SUBS
    return rig


async def test_children_work_at_the_same_time_and_report_back() -> None:
    rig = boss(asks(hands("x", "查资料"), hands("y", "查资料")), Say("好"))
    await rig.run()
    assert rig.end is End.SUSPENDED
    assert rig.spawner.children == {
        "child-x": ("查资料", "x 的任务书"),
        "child-y": ("查资料", "y 的任务书"),
    }
    assert [data["title"] for data in rig.of(EventType.SUBAGENT_STARTED)] == ["干活", "干活"]
    rig.decisions["child-y"] = {"text": "y 的报告", "failed": False}
    await rig.run()
    assert rig.end is End.SUSPENDED
    rig.decisions["child-x"] = {"text": "x 半路停了", "failed": True}
    await rig.run()
    assert rig.end is End.FINISHED
    assert rig.results() == {"x": ("failed", "x 半路停了"), "y": ("done", "y 的报告")}
    assert len(rig.spawner.children) == 2


async def test_the_same_child_does_one_thing_at_a_time() -> None:
    rig = boss(asks(hands("x", "写稿"), hands("y", "写稿")), Say("好"))
    await rig.run()
    assert list(rig.spawner.children) == ["child-x"]
    assert rig.end is End.SUSPENDED and set(rig.waits) == {"x"}


async def test_dying_before_suspending_does_not_make_a_second_child() -> None:
    rig = boss(asks(hands("x", "写稿")), Say("好"))
    await rig.run()
    rig.waits = {}
    await rig.run()
    assert rig.end is End.SUSPENDED and list(rig.spawner.children) == ["child-x"]


async def test_an_unknown_child_is_told_back() -> None:
    rig = boss(asks(hands("x", "没有这个")), Say("好"))
    await rig.run()
    assert rig.end is End.FINISHED and "不存在" in rig.results()["x"][1]


@pytest.mark.parametrize("allowed", [("auto",), ("manual", "auto")])
async def test_reading_never_needs_approval(allowed: tuple[Any, ...]) -> None:
    rig = Rig(Script(asks(call("a", "look")), Say("好")), tools=[reader()])
    rig.spec["approval"] = ApprovalSpec(default_mode=allowed[0], allowed_modes=allowed)
    await rig.run()
    assert rig.end is End.FINISHED


def test_repeated_call_ids_get_their_own() -> None:
    said = [
        {"type": "tool_use", "id": "call_0", "name": "a", "input": {}},
        {"type": "tool_use", "id": "call_0", "name": "b", "input": {}},
        {"type": "tool_use", "id": "call_9", "name": "c", "input": {}},
        {"type": "tool_use", "id": "x" * 200, "name": "d", "input": {}},
    ]
    kept = [str(block["id"]) for block in with_own_ids(said, {"call_9"})]
    assert kept[0] == "call_0" and len(set(kept)) == 4 and "call_9" not in kept
    assert all(len(call_id) <= 96 for call_id in kept)


async def test_an_approval_does_not_carry_over_to_a_later_call_with_the_same_id() -> None:
    tool = Outside("a__do")
    again = [asks(call("call_0", "a__do", n=n)) for n in (1, 2)]
    rig = Rig(Script(*again, Say("好")), tools=[tool])
    await rig.run()
    rig.decide("call_0", status="approved")
    await rig.run()
    assert rig.end is End.SUSPENDED and len(tool.done) == 1
    first, second = (asked["approval_id"] for asked in rig.gate.asked)
    assert first != second
