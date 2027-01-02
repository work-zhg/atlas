from __future__ import annotations

from atlas_engine.contracts.events import EventType, TraceEvent
from atlas_engine.contracts.permission import ToolEffect
from atlas_engine.kernel.loop import End
from harness import FakeSandbox, Outside, Rig, Say, Script, asks, call, reader
from test_recovery import _AlwaysYes


def stops_at(rig: Rig, kind: EventType, count: int = 1) -> None:
    seen = 0

    def on(event: TraceEvent) -> None:
        nonlocal seen
        seen += event.type is kind
        rig.cancel.asked = rig.cancel.asked or seen >= count

    rig.on_event = on


async def test_stopping_mid_sentence_keeps_what_was_shown() -> None:
    rig = Rig(Script(Say("一二三四五六七八九十" * 5, thinking="想", wait_s=0.005)))
    stops_at(rig, EventType.MESSAGE_DELTA, 3)
    await rig.run()
    assert rig.end is End.STOPPED and rig.last.type is EventType.RUN_CANCELLED
    kept = rig.journal.entries[-1]
    shown, told = (block["text"] for block in kept.content)
    assert shown.startswith("一二三") and "停下" in told
    assert shown == "".join(data["text"] for data in rig.of(EventType.MESSAGE_DELTA))
    assert all(block["type"] == "text" for block in kept.content)


async def test_stopping_before_a_word_leaves_nothing() -> None:
    rig = Rig(Script(Say("好")))
    rig.cancel.asked = True
    await rig.run()
    assert rig.end is End.STOPPED and rig.kinds() == ["user"] and not rig.model.requests


async def test_stopping_while_tools_run_settles_every_call_by_its_kind() -> None:
    look = reader(wait_s=30)
    send = Outside(wait_s=30)
    rig = Rig(
        Script(asks(call("quick", "quick"), call("slow", "look"), call("send", "mail__send"))),
        tools=[look, reader("quick"), send],
    )
    rig.gate.status = _AlwaysYes()
    stops_at(rig, EventType.TOOL_COMPLETED)
    await rig.run()
    assert rig.end is End.STOPPED
    assert rig.outcomes() == {"quick": "done", "slow": "not_run", "send": "not_run"}
    assert not rig.open_calls() and not send.done


async def test_stopping_an_outside_change_says_it_may_have_happened() -> None:
    send = Outside(wait_s=30)
    rig = Rig(Script(asks(call("a", "mail__send"), call("b", "mail__send"))), tools=[send])
    rig.gate.status = _AlwaysYes()
    stops_at(rig, EventType.TOOL_STARTED)
    await rig.run()
    outcomes = rig.outcomes()
    assert outcomes["b"] == "not_run" and outcomes["a"] in ("unknown", "not_run")


async def test_stopping_waits_for_a_write_in_hand() -> None:
    save = Outside("save", ToolEffect.WRITE, server="", wait_s=0.1)
    rig = Rig(Script(asks(call("a", "save"))), tools=[save])

    def begun(change: object) -> str | None:
        rig.cancel.asked = rig.cancel.asked or bool(getattr(change, "started", ()))
        return None

    rig.journal.dies = begun
    await rig.run()
    assert rig.end is End.STOPPED and rig.outcomes() == {"a": "done"} and len(save.done) == 1


async def test_stopping_a_command_keeps_its_output() -> None:
    sandbox = FakeSandbox()
    sandbox.hang.clear()
    rig = Rig(Script(asks(call("a", "execute", command="make"))), sandbox=sandbox)
    rig.gate.status = _AlwaysYes()

    def begun(change: object) -> str | None:
        rig.cancel.asked = rig.cancel.asked or bool(getattr(change, "started", ()))
        return None

    rig.journal.dies = begun
    await rig.run()
    assert rig.end is End.STOPPED
    assert "跑到一半" in rig.results()["a"][1]


async def test_the_next_run_sees_where_it_was_stopped() -> None:
    rig = Rig(Script(Say("第一点是价格，" * 10, wait_s=0.005), Say("接着说第二点")))
    stops_at(rig, EventType.MESSAGE_DELTA, 3)
    await rig.run()
    rig.cancel.asked, rig.on_event = False, lambda _event: None
    rig.ask("接着说")
    await rig.run()
    asked = rig.model.requests[-1].entries
    assert [entry.kind.value for entry in asked] == ["user", "reply", "user"]
    assert "停下" in asked[1].text
