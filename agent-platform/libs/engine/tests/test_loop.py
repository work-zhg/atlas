from __future__ import annotations

from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.model import StopReason
from atlas_engine.contracts.spec import LimitSpec
from atlas_engine.kernel.loop import End
from harness import MemoryFiles, Outside, Rig, Say, Script, asks, call, reader


async def test_looks_something_up_and_answers() -> None:
    rig = Rig(
        Script(
            Say("我查一下", (call("a", "look", n=1),), thinking="先查天气"),
            Say("北京晴，3 度"),
        ),
        tools=[reader(answer="晴，3 度")],
    )
    await rig.run()
    assert rig.end is End.FINISHED
    assert rig.kinds() == ["user", "reply", "results", "reply"]
    assert rig.results() == {"a": ("done", "晴，3 度")}
    shown = [event.type.value for event in rig.events]
    assert [kind for kind in shown if kind != "message.delta"] == [
        "run.started",
        "thinking.delta",
        "thinking.completed",
        "context.usage",
        "tool.started",
        "tool.completed",
        "context.usage",
        "usage.updated",
        "message.completed",
        "run.finished",
    ]
    completed = rig.of(EventType.MESSAGE_COMPLETED)[0]["content"]
    assert [block["text"] for block in completed] == ["我查一下", "北京晴，3 度"]
    usage = rig.of(EventType.USAGE_UPDATED)[0]
    assert usage["steps"] == 2 and usage["thinking_occurred"]


async def test_a_later_request_starts_with_the_earlier_one() -> None:
    model = Script(asks(call("a", "look", n=1)), asks(call("b", "look", n=2)), Say("好"))
    await Rig(model, tools=[reader()]).run()
    first, second, third = model.requests
    for earlier, later in ((first, second), (second, third)):
        assert later.system == earlier.system and later.tools == earlier.tools
        assert list(later.entries)[: len(earlier.entries)] == list(earlier.entries)


async def test_reading_runs_together_and_changing_runs_one_by_one() -> None:
    look = reader(wait_s=0.02)
    send = Outside(wait_s=0.01)
    reads = [call(f"r{n}", "look", n=n) for n in range(6)]
    sends = [call(f"s{n}", "mail__send", n=n) for n in range(3)]
    rig = Rig(Script(asks(*reads, *sends), Say("好")), tools=[look, send], mode="auto")
    rig.caps["judge"] = None
    rig.gate.status = {}
    await rig.run()
    assert look.most == 4
    assert rig.end is End.SUSPENDED and not send.done
    for n in range(3):
        rig.decide(f"s{n}", status="approved")
    await rig.run()
    assert rig.end is End.FINISHED
    assert send.most == 1 and send.done == [{"n": 0}, {"n": 1}, {"n": 2}]
    assert len(look.done) == 6


async def test_results_are_filed_in_the_order_they_were_asked_for() -> None:
    slow, quick = reader("slow", wait_s=0.02), reader("quick")
    rig = Rig(Script(asks(call("a", "slow"), call("b", "quick")), Say("好")), tools=[slow, quick])
    await rig.run()
    assert list(rig.results()) == ["a", "b"]


async def test_steps_add_up_to_the_limit() -> None:
    steps = [asks(call(f"c{n}", "look", n=n)) for n in range(10)]
    rig = Rig(Script(*steps), tools=[reader(answer=lambda args: f"第 {args['n']} 条")])
    rig.spec["limits"] = LimitSpec(max_steps=5)
    await rig.run()
    assert rig.last.type is EventType.RUN_FAILED
    assert rig.last.data["error_kind"] == "limit_exceeded" and rig.last.data["steps_used"] == 5
    told = [text for text in _notes(rig) if "快到上限" in text]
    assert len(told) == 1


async def test_an_empty_answer_is_asked_once_more() -> None:
    rig = Rig(Script(Say(), Say("做完了")))
    await rig.run()
    assert rig.end is End.FINISHED and rig.kinds() == ["user", "notice", "reply"]
    rig = Rig(Script(Say(), Say()))
    await rig.run()
    assert rig.last.data["error_kind"] == "model_empty_response"


async def test_an_answer_cut_off_by_the_limit_is_asked_again_with_more_room() -> None:
    model = Script(Say("太长", stop=StopReason.MAX_OUTPUT), Say("短一点"))
    rig = await Rig(model).run()
    assert rig.end is End.FINISHED
    assert (model.requests[0].max_output, model.requests[1].max_output) == (16_384, 32_768)
    assert rig.of(EventType.MESSAGE_RETRACTED)
    assert rig.of(EventType.MESSAGE_COMPLETED)[0]["content"] == [{"type": "text", "text": "短一点"}]


async def test_an_answer_cut_off_twice_is_kept_and_reported() -> None:
    cut = Say("还是太长", stop=StopReason.MAX_OUTPUT)
    rig = await Rig(Script(cut, cut)).run()
    assert rig.last.data["error_kind"] == "model_output_truncated"
    assert rig.journal.entries[-1].text == "还是太长"


async def test_a_refusal_leaves_nothing_in_the_ledger() -> None:
    rig = await Rig(Script(Say("我不", stop=StopReason.REFUSED))).run()
    assert rig.last.data["error_kind"] == "model_refused" and rig.kinds() == ["user"]


async def test_something_unexpected_gets_an_error_id() -> None:
    rig = await Rig(Script(RuntimeError("坏了"))).run()
    assert rig.last.data["error_kind"] == "internal_error" and rig.last.data["error_id"]
    assert "坏了" not in rig.last.data["message"]


async def test_tools_come_from_what_the_agent_was_given() -> None:
    model = Script(Say("好"))
    await Rig(model, files=MemoryFiles()).run()
    names = {tool.name for tool in model.requests[0].tools}
    assert {"read_file", "edit_file", "write_todos", "ask_user_question"} <= names
    assert "execute" not in names and "task" not in names


def _notes(rig: Rig) -> list[str]:
    return [
        str(block.get("text"))
        for entry in rig.journal.entries
        if entry.kind.value == "notice"
        for block in entry.content
    ]
