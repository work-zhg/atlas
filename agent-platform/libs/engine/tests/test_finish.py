from __future__ import annotations

from typing import Any

from atlas_engine.contracts.events import EventType, TraceEvent
from atlas_engine.contracts.ledger import EntryKind
from atlas_engine.contracts.model import user_says
from atlas_engine.contracts.spec import LimitSpec
from atlas_engine.kernel.loop import End
from harness import Rig, Say, Script, asks, call, reader
from test_recovery import replied, when

STAGES = (EventType.STAGE_STARTED, EventType.STAGE_COMPLETED)


def interrupts(rig: Rig, kind: EventType, *texts: str) -> None:
    left = list(texts)

    def on(event: TraceEvent) -> None:
        if event.type is kind and left:
            rig.journal.waiting.extend(user_says(text) for text in left)
            left.clear()

    rig.on_event = on


def said_by_user(rig: Rig) -> list[str]:
    return [entry.text for entry in rig.journal.entries if entry.kind is EntryKind.USER]


async def test_a_word_put_in_while_tools_run_reaches_the_next_step() -> None:
    rig = Rig(Script(asks(call("a", "look")), Say("好，用蓝色")), tools=[reader()])
    interrupts(rig, EventType.TOOL_STARTED, "改成蓝色", "快一点")
    await rig.run()
    assert rig.kinds() == ["user", "reply", "results", "user", "user", "reply"]
    assert "改成蓝色" in str(rig.model.requests[1].entries)
    taken = rig.of(EventType.INPUT_TAKEN)
    assert len(taken) == 1 and len(taken[0]["inputs"]) == 2


async def test_a_word_put_in_while_answering_keeps_the_run_going() -> None:
    rig = Rig(Script(Say("做完了"), Say("改好了")))
    interrupts(rig, EventType.MESSAGE_DELTA, "还要改标题")
    await rig.run()
    assert rig.end is End.FINISHED and rig.kinds() == ["user", "reply", "user", "reply"]


async def test_each_word_is_handed_over_once_even_if_the_machine_dies() -> None:
    rig = Rig(Script(asks(call("a", "look")), Say("好")), tools=[reader()])
    interrupts(rig, EventType.TOOL_STARTED, "改成蓝色")
    await rig.dies(when(lambda change: bool(change.settled), "after"))
    await rig.run()
    assert said_by_user(rig) == ["帮我做一件事", "改成蓝色"]


def todos(*statuses: str) -> Any:
    items = [{"content": f"第 {n} 件", "status": status} for n, status in enumerate(statuses, 1)]
    return call(f"t{len(statuses)}", "write_todos", todos=items)


async def test_unfinished_todos_send_it_back_only_once() -> None:
    rig = Rig(Script(asks(todos("completed", "pending")), Say("做完了"), Say("剩下的不用做")))
    await rig.run()
    assert rig.end is End.FINISHED
    notices = [str(e.content) for e in rig.journal.entries if e.kind is EntryKind.NOTICE]
    assert len(notices) == 1 and "第 2 件" in notices[0] and "第 1 件" not in notices[0]
    assert rig.of(EventType.TODOS_UPDATED)


def verdict(passed: bool, missing: str = "") -> Say:
    return Say(f'{{"pass": {str(passed).lower()}, "missing": "{missing}"}}')


def checked(steps: list[Any], *verdicts: Any) -> Rig:
    rig = Rig(Script(*steps), tools=[reader("test")])
    rig.spec["completion"] = "改了代码就要跑过测试"
    rig.caps["checker"] = Script(*verdicts)
    return rig


async def test_a_standard_not_met_sends_it_back_with_the_reason() -> None:
    steps = [Say("做完了"), asks(call("t", "test")), Say("测试过了")]
    rig = checked(steps, verdict(False, "没有跑测试"), verdict(True))
    await rig.run()
    assert rig.end is End.FINISHED and "没有跑测试" in str(rig.model.requests[1].entries)
    assert "unmet" not in rig.last.data
    shown = rig.caps["checker"].requests[1].entries[0].text
    assert "test：成功" in shown and "做好了" not in shown


async def test_the_page_is_told_while_the_check_runs() -> None:
    rig = await checked([Say("做完了")], verdict(True)).run()
    stages = [d["stage"] for kind in STAGES for d in rig.of(kind)]
    assert stages == ["finish", "finish"]
    rig = await Rig(Script(Say("做完了"))).run()
    assert not any(rig.of(kind) for kind in STAGES)


async def test_after_three_returns_it_is_let_through_and_said_so() -> None:
    rig = checked([Say(f"好 {n}") for n in range(9)], *[verdict(False, "没跑")] * 9)
    await rig.run()
    assert rig.end is End.FINISHED and len(rig.model.requests) == 4
    assert rig.last.data["unmet"] == "没跑"


async def test_a_broken_check_does_not_hold_the_answer() -> None:
    rig = checked([Say("好")], RuntimeError("没有模型"))
    await rig.run()
    assert rig.end is End.FINISHED and "unmet" not in rig.last.data
    rig = checked([Say("好")], Say("我觉得可以"))
    await rig.run()
    assert rig.end is End.FINISHED


async def test_near_the_step_limit_nothing_is_checked() -> None:
    rig = checked([asks(call("t", "test")), Say("好")], verdict(False, "没跑"))
    rig.spec["limits"] = LimitSpec(max_steps=2)
    await rig.run()
    assert rig.end is End.FINISHED and not rig.caps["checker"].requests


async def test_returns_are_remembered_by_the_next_machine() -> None:
    rig = checked([Say(f"好 {n}") for n in range(9)], *[verdict(False, "没跑")] * 9)
    await rig.dies(when(lambda change: replied(change) and len(rig.model.requests) == 3, "after"))
    await rig.run()
    assert rig.end is End.FINISHED and len(rig.model.requests) == 4
