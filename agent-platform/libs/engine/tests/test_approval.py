from __future__ import annotations

import asyncio
from typing import Any

import pytest
from atlas_engine.contracts import InvalidSpec, ToolEffect
from atlas_engine.contracts.approval import approval_id_for
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import ApprovalSpec, ModelSpec, SubAgentSpec
from atlas_engine.contracts.tools import OnBreak
from atlas_engine.kernel.gates.permission import (
    EXPIRED_RESULT,
    GATE_FAILED_RESULT,
    PLAN_BLOCKED_RESULT,
    REJECTED_RESULT,
)
from atlas_engine.kernel.loop import End
from harness import RUN, MemoryFiles, Outside, Rig, Say, Script, asks, call, reader

MODES = ("plan", "manual", "auto")
MATRIX = {
    ToolEffect.READ: ("allow", "allow", "allow"),
    ToolEffect.PLAN: ("allow", "allow", "allow"),
    ToolEffect.WRITE: ("block", "ask", "allow"),
    ToolEffect.EXECUTE: ("block", "ask", "ask"),
    ToolEffect.EXTERNAL: ("block", "ask", "ask"),
}
PLAN = "目标：发周报。步骤：1) 整理 2) 发送。"


def sends(mode: Any = "manual", *more: Any, effect: ToolEffect = ToolEffect.EXTERNAL) -> Rig:
    tool = Outside(effect=effect)
    return Rig(Script(asks(call("a", "mail__send", n=1)), *more, Say("好")), [tool], mode=mode)


def verdict(rig: Rig) -> str:
    if rig.gate.asked:
        return "ask"
    return "allow" if rig.tools[0].done else "block"


@pytest.mark.parametrize("effect", MATRIX)
@pytest.mark.parametrize("mode", MODES)
async def test_what_each_mode_lets_through(mode: str, effect: ToolEffect) -> None:
    rig = await sends(mode, effect=effect).run()
    assert verdict(rig) == MATRIX[effect][MODES.index(mode)]


@pytest.mark.parametrize(("mode", "expected"), [("plan", 0), ("manual", 0), ("auto", 1)])
async def test_handing_out_work_follows_the_mode(mode: Any, expected: int) -> None:
    brief = call("t", "task", description="干活", prompt="查一下", subagent_type="查资料")
    rig = Rig(Script(asks(brief), Say("好")), mode=mode)
    rig.spec["subagents"] = (SubAgentSpec("查资料", "只查", "你查资料", ModelSpec("demo")),)
    await rig.run()
    assert len(rig.spawner.children) == expected
    assert len(rig.gate.asked) == (1 if mode == "manual" else 0)


async def test_deleting_is_asked_about_even_in_auto() -> None:
    files = MemoryFiles({"/a.md": "x"})
    steps = asks(call("d", "delete", file_path="/a.md"))
    rig = await Rig(Script(steps, Say("好")), files=files).run()
    assert rig.end is End.SUSPENDED and files.files == {"/a.md": "x"}


async def test_asking_says_what_and_why_and_remembers_what_it_waits_for() -> None:
    rig = await sends().run()
    token = approval_id_for(str(RUN), "a")
    assert token == approval_id_for(str(RUN), "a") != approval_id_for("另一次运行", "a")
    [asked], [shown] = rig.gate.asked, rig.of(EventType.APPROVAL_REQUIRED)
    assert (asked["approval_id"], asked["kind"], asked["source"]) == (token, "tool", "manual_mode")
    assert "手动模式" in asked["reason"]
    assert (shown["tool_name"], shown["args"]) == ("mail__send", {"n": 1})
    assert shown["approval_kind"] == "tool" and shown["accepts_feedback"] is True
    assert shown["ordered"] is True
    assert rig.last.data["waiting_on"] == [
        {"tool_call_id": "a", "reason": "approval", "token": token}
    ]
    assert len(rig.model.requests) == 1 and rig.results() == {}
    assert [event.seq for event in rig.events] == list(range(1, len(rig.events) + 1))


async def test_cards_come_in_the_order_the_calls_will_run() -> None:
    tool = Outside(effect=ToolEffect.EXTERNAL)
    steps = asks(*(call(c, "mail__send", n=n) for n, c in enumerate("abc", 1)))
    rig = Rig(Script(steps, Say("好")), [tool], mode="manual")
    check, answered = rig.gate.check, []

    async def slower_first(**asked: Any) -> str:
        for _ in range(9 // asked["args"]["n"]):
            await asyncio.sleep(0)
        answered.append(asked["tool_call_id"])
        return await check(**asked)

    rig.gate.check = slower_first
    await rig.run()
    assert answered == ["c", "b", "a"]
    assert [e["tool_call_id"] for e in rig.of(EventType.APPROVAL_REQUIRED)] == ["a", "b", "c"]


@pytest.mark.parametrize(
    ("status", "said"),
    [("rejected", REJECTED_RESULT), ("expired", EXPIRED_RESULT), ("failed", GATE_FAILED_RESULT)],
)
async def test_a_no_is_told_to_the_model_as_what_it_was(status: str, said: str) -> None:
    rig = sends()
    rig.gate.status[approval_id_for(str(RUN), "a")] = status
    await rig.run()
    assert rig.end is End.FINISHED and rig.results() == {"a": ("not_run", said)}
    assert not rig.of(EventType.APPROVAL_REQUIRED) and not rig.tools[0].done


async def test_with_nobody_to_ask_nothing_is_let_through() -> None:
    rig = sends()
    rig.caps["approvals"] = None
    await rig.run()
    assert rig.end is End.FINISHED and rig.results() == {"a": ("not_run", GATE_FAILED_RESULT)}


async def test_a_plan_is_shown_with_the_ways_to_carry_it_out() -> None:
    rig = Rig(Script(asks(call("p", "exit_plan_mode", plan=PLAN)), Say("好，我改。")), mode="plan")
    await rig.run()
    [shown] = rig.of(EventType.APPROVAL_REQUIRED)
    assert shown["approval_kind"] == "plan" and shown["args"] == {"plan": PLAN}
    assert shown["execution_modes"] == rig.gate.asked[0]["execution_modes"] == ["manual", "auto"]
    rig.decide("p", status="rejected", feedback="先补上验收标准")
    await rig.run()
    assert rig.end is End.FINISHED and not rig.of(EventType.AGENT_MODE)
    assert "先补上验收标准" in rig.results()["p"][1]


async def test_after_the_plan_the_chosen_mode_still_guards() -> None:
    send = Outside()
    steps = [
        asks(call("early", "mail__send", n=0)),
        asks(call("p", "exit_plan_mode", plan=PLAN)),
        asks(call("a", "mail__send", n=1)),
    ]
    rig = await Rig(Script(*steps, Say("好")), [send], mode="plan").run()
    assert rig.results()["early"] == ("not_run", PLAN_BLOCKED_RESULT)
    rig.decide("p", status="approved", mode="manual")
    await rig.run()
    [mode] = rig.of(EventType.AGENT_MODE)
    assert (mode["effective"], mode["source"]) == ("manual", "plan_approved")
    assert rig.end is End.SUSPENDED and not send.done
    assert rig.gate.asked[-1]["source"] == "manual_mode"


async def test_a_plan_is_not_wanted_outside_plan_mode() -> None:
    rig = await Rig(Script(asks(call("p", "exit_plan_mode", plan=PLAN)), Say("好"))).run()
    assert rig.end is End.FINISHED and not rig.gate.asked
    assert "不在规划模式" in rig.results()["p"][1]
    assert "规划模式" not in str(rig.model.requests[0].entries)


async def test_looking_things_up_is_fine_while_planning() -> None:
    look = reader()
    rig = Rig(Script(asks(call("a", "look", n=1)), Say("好")), [look], mode="plan")
    await rig.run()
    assert rig.end is End.FINISHED and look.done


async def test_a_repeatable_outside_tool_is_still_asked_about() -> None:
    send = Outside(on_break=OnBreak.RERUN)
    rig = await Rig(Script(asks(call("a", "mail__send")), Say("好")), [send], mode="manual").run()
    assert rig.end is End.SUSPENDED and not send.done


def test_an_agent_that_may_only_plan_is_refused() -> None:
    with pytest.raises(InvalidSpec):
        ApprovalSpec(default_mode="plan", allowed_modes=("plan",)).validate()
    ApprovalSpec(default_mode="plan", allowed_modes=("plan", "manual")).validate()
