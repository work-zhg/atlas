from __future__ import annotations

from collections.abc import Callable

import pytest
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.journal import Change
from atlas_engine.contracts.ledger import EntryKind
from atlas_engine.contracts.tools import OnBreak
from atlas_engine.kernel.loop import End
from harness import FakeSandbox, MemoryFiles, Outside, Rig, Say, Script, asks, call, reader

type Dies = Callable[[Change], str | None]


def replied(change: Change) -> bool:
    return any(entry.kind is EntryKind.REPLY for entry in change.entries)


def when(test: Callable[[Change], bool], at: str) -> Dies:
    return lambda change: at if test(change) else None


def started(call_id: str) -> Callable[[Change], bool]:
    return lambda change: any(item.call_id == call_id for item in change.started)


def finished(call_id: str) -> Callable[[Change], bool]:
    return lambda change: any(item.call_id == call_id for item in change.finished)


def batch() -> Say:
    return asks(
        call("read", "look", n=1),
        call("write", "write_file", file_path="a.md", content="新的"),
        call("shell", "execute", command="make"),
        call("fetch", "web__get", n=2),
        call("send", "mail__send", n=3),
    )


def rig_with(*steps: Say) -> Rig:
    rig = Rig(
        Script(*steps),
        tools=[
            reader(),
            reader("web__get", server="web"),
            Outside(on_break=OnBreak.UNKNOWN),
        ],
        files=MemoryFiles(),
        sandbox=FakeSandbox(),
    )
    rig.gate.status = _AlwaysYes()
    return rig


class _AlwaysYes(dict[str, str]):
    def __contains__(self, _key: object) -> bool:
        return True

    def __getitem__(self, _key: str) -> str:
        return "approved"


PLACES: dict[str, Dies] = {
    "话说到一半": when(replied, "before"),
    "单子开了没动": when(replied, "after"),
    "读完没记": when(finished("read"), "before"),
    "写文件之前记了开始": when(started("write"), "after"),
    "写完没记": when(finished("write"), "before"),
    "命令开始了": when(started("shell"), "after"),
    "命令跑完没记": when(finished("shell"), "before"),
    "发邮件还没记开始": when(started("send"), "before"),
    "收齐没记账": when(lambda change: bool(change.settled), "before"),
    "收齐记了账": when(lambda change: bool(change.settled), "after"),
}


@pytest.mark.parametrize("place", PLACES)
async def test_another_machine_picks_up_without_doing_anything_twice(place: str) -> None:
    rig = rig_with(batch(), batch(), Say("都做完了"), Say("都做完了"))
    await rig.dies(PLACES[place])
    asked_again = place == "话说到一半"
    if not asked_again:
        del rig.model.steps[0]
    await rig.run()
    assert rig.end is End.FINISHED, rig.last
    assert rig.kinds() == ["user", "reply", "results", "reply"]
    assert set(rig.outcomes().values()) == {"done"}
    assert rig.files is not None and rig.files.writes == ["/a.md"]
    assert rig.sandbox is not None and len(rig.sandbox.ran) <= 1
    assert rig.sandbox.ran == ["make"] or rig.sandbox.attached
    send = rig.tools[2]
    assert len(send.done) == 1
    assert not rig.open_calls()


@pytest.mark.parametrize("at", ["after", "before"])
async def test_a_message_that_may_have_been_sent_is_not_sent_again(at: str) -> None:
    rig = rig_with(batch(), Say("我先看看发了没有"))
    test = started("send") if at == "after" else finished("send")
    await rig.dies(when(test, at))
    sent = len(rig.tools[2].done)
    await rig.run()
    outcome, text = rig.results()["send"]
    assert outcome == "unknown" and "先检查" in text
    assert len(rig.tools[2].done) == sent
    assert rig.outcomes() == {
        "read": "done", "write": "done", "shell": "done", "fetch": "done", "send": "unknown",
    }  # fmt: skip


async def test_something_marked_repeatable_is_done_again() -> None:
    send = Outside(on_break=OnBreak.RERUN)
    rig = Rig(Script(asks(call("a", "mail__send", n=1)), Say("好")), tools=[send])
    rig.gate.status = _AlwaysYes()
    await rig.dies(when(started("a"), "after"))
    await rig.run()
    assert rig.outcomes() == {"a": "done"} and len(send.done) == 1


async def test_what_is_queued_after_an_unknown_one_is_left_to_the_model() -> None:
    first, second = Outside("mail__send"), Outside("mail__tell")
    rig = Rig(
        Script(
            asks(call("a", "mail__send"), call("b", "mail__tell"), call("c", "look")), Say("好")
        ),
        tools=[first, second, reader()],
    )
    rig.gate.status = _AlwaysYes()
    await rig.dies(when(started("a"), "after"))
    await rig.run()
    assert rig.outcomes() == {"a": "unknown", "b": "not_run", "c": "done"}
    assert not second.done


async def test_a_command_whose_sandbox_is_gone_is_unknown() -> None:
    rig = rig_with(asks(call("shell", "execute", command="make")), Say("好"))
    await rig.dies(when(started("shell"), "after"))
    assert rig.sandbox is not None
    rig.sandbox.lost = True
    await rig.run()
    assert rig.outcomes() == {"shell": "unknown"} and not rig.sandbox.ran


async def test_a_file_changed_by_someone_else_after_the_break_is_unknown() -> None:
    rig = rig_with(asks(call("write", "write_file", file_path="a.md", content="我的")), Say("好"))
    await rig.dies(when(started("write"), "after"))
    assert rig.files is not None
    rig.files.files["/a.md"] = "别人的"
    await rig.run()
    assert rig.outcomes() == {"write": "unknown"} and rig.files.files["/a.md"] == "别人的"


async def test_the_answer_was_written_but_the_run_was_not_closed() -> None:
    rig = Rig(Script(Say("做完了")))
    await rig.dies(when(replied, "after"))
    await rig.run()
    assert rig.end is End.FINISHED and len(rig.model.requests) == 1
    completed = rig.of(EventType.MESSAGE_COMPLETED)[0]["content"]
    assert completed == [{"type": "text", "text": "做完了"}]
    assert rig.kinds() == ["user", "reply"]


async def test_steps_keep_counting_on_the_next_machine() -> None:
    rig = Rig(Script(asks(call("a", "look")), Say("好")), tools=[reader()])
    await rig.dies(when(lambda change: bool(change.settled), "after"))
    await rig.run()
    assert rig.journal.state["spent"]["steps"] == 2


async def test_yielding_stops_between_steps() -> None:
    rig = Rig(Script(asks(call("a", "look")), Say("好")), tools=[reader()])
    rig.caps["yielding"] = lambda: bool(rig.journal.entries[1:])
    await rig.run()
    assert rig.end is End.YIELDED and rig.kinds() == ["user", "reply", "results"]
    assert rig.last.type is EventType.USAGE_UPDATED
    rig.caps["yielding"] = lambda: False
    await rig.run()
    assert rig.end is End.FINISHED
