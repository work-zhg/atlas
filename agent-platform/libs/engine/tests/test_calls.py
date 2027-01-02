from __future__ import annotations

from typing import Any

import pytest
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.tools import NotSent, OnBreak, ToolResult
from atlas_engine.kernel.loop import End
from atlas_engine.runtime import ContextPorts
from harness import MemoryFiles, Outside, Rig, Say, Script, asks, call, reader
from test_recovery import _AlwaysYes


def yes(*steps: Any, tools: list[Outside], **about: Any) -> Rig:
    rig = Rig(Script(*steps), tools=tools, **about)
    rig.gate.status = _AlwaysYes()
    return rig


CASES: dict[str, tuple[Any, Outside, str, str]] = {
    "没有这个工具": (call("a", "nothing"), reader(), "not_run", "没有叫 nothing 的工具"),
    "参数不是 JSON": (("a", "look", "第 3 个字符"), reader(), "not_run", "不是合法的 JSON"),
    "参数不对": (call("a", "look", n="三"), reader(), "not_run", "参数不对"),
    "读超时": (call("a", "look"), reader(wait_s=9, timeout_s=0.01), "failed", "没有结果"),
    "改超时": (
        call("a", "mail__send"),
        Outside(wait_s=9, timeout_s=0.01),
        "unknown",
        "可能已经做了",
    ),
    "能重复做的超时": (
        call("a", "mail__send"),
        Outside(wait_s=9, timeout_s=0.01, on_break=OnBreak.RERUN),
        "unknown",
        "直接再开一次",
    ),
    "没发出去": (
        call("a", "mail__send"),
        Outside(answer=NotSent("拒绝连接")),
        "failed",
        "没有发出去",
    ),
    "读的时候坏了": (call("a", "look"), reader(answer=ValueError("x")), "failed", "错误编号"),
    "改的时候坏了": (
        call("a", "mail__send"),
        Outside(answer=ValueError("x")),
        "unknown",
        "错误编号",
    ),
    "自己说失败": (
        call("a", "look"),
        reader(answer=ToolResult.failed("查不到")),
        "failed",
        "查不到",
    ),
    "没有输出": (call("a", "look"), reader(answer=""), "done", "没有输出"),
}


@pytest.mark.parametrize("case", CASES)
async def test_every_way_a_call_goes_wrong_ends_up_as_a_result(case: str) -> None:
    asked, tool, outcome, said = CASES[case]
    rig = yes(asks(asked), Say("好"), tools=[tool])
    await rig.run()
    assert rig.end is End.FINISHED, rig.last
    assert rig.results()["a"][0] == outcome and said in rig.results()["a"][1]


async def test_a_request_that_was_not_sent_is_tried_once_more() -> None:
    answers = [NotSent("断了"), "发了"]
    send = Outside(answer=lambda _args: answers.pop(0))
    rig = yes(asks(call("a", "mail__send")), Say("好"), tools=[send])
    await rig.run()
    assert rig.results() == {"a": ("done", "发了")} and len(send.done) == 1


async def test_changes_after_a_failed_one_are_not_made() -> None:
    first = Outside("first__do", answer=ToolResult.failed("不行"))
    second = Outside("second__do")
    rig = yes(
        asks(call("a", "first__do"), call("b", "second__do"), call("c", "look")),
        Say("好"),
        tools=[first, second, reader()],
    )
    await rig.run()
    assert rig.outcomes() == {"a": "failed", "b": "not_run", "c": "done"} and not second.done


async def test_a_tool_that_keeps_failing_is_put_away_but_bad_arguments_do_not_count() -> None:
    look = reader(answer=ToolResult.failed("坏了"))
    bad = [asks(call(f"b{n}", "look", n="x")) for n in range(3)]
    steps = [asks(call(f"c{n}", "look", n=n), call(f"d{n}", "look", n=n + 9)) for n in range(4)]
    rig = yes(*bad, *steps, Say("好"), tools=[look])
    await rig.run()
    results = rig.results()
    assert results["c2"][0] == "failed" and results["d2"][0] == "failed"
    assert results["c3"][0] == "not_run" and "停用" in results["c3"][1]


async def test_a_server_that_cannot_be_reached_is_put_away_whole() -> None:
    down = [Outside(f"mail__{n}", answer=NotSent("断了")) for n in "abcd"]
    steps = [asks(call(f"c{n}", f"mail__{name}")) for n, name in enumerate("abcd")]
    rig = yes(*steps, Say("好"), tools=down)
    await rig.run()
    assert rig.results()["c3"][0] == "not_run" and "mail" in rig.results()["c3"][1]


async def test_the_same_step_over_and_over_is_warned_then_stopped() -> None:
    steps = [asks(call(f"c{n}", "look", n=1)) for n in range(9)]
    rig = yes(*steps, tools=[reader()])
    await rig.run()
    assert rig.last.data["error_kind"] == "run_stuck"
    assert len(rig.results()) == 6
    told = [entry for entry in rig.journal.entries if "一样的单子" in str(entry.content)]
    assert len(told) == 1


async def test_secrets_are_covered_before_anything_is_kept() -> None:
    rig = yes(asks(call("a", "look")), Say("好"), tools=[reader(answer="口令是 demo_123")])
    rig.caps["redact"] = lambda text: text.replace("demo_123", "***")
    await rig.run()
    assert rig.results() == {"a": ("done", "口令是 ***")}
    assert "demo_123" not in str([event.data for event in rig.events])
    assert "demo_123" not in str(rig.journal.changes)


async def test_a_picture_is_shown_once_and_never_stored() -> None:
    picture = [{"type": "image", "media_type": "image/png", "data": "QUJD", "path": "/a.png"}]
    model = Script(asks(call("a", "look")), asks(call("b", "other")), Say("好"))
    rig = Rig(model, tools=[reader(answer=ToolResult(picture)), reader("other")])
    await rig.run()
    first, second = model.requests[1], model.requests[2]
    assert first.entries[2].content[0]["content"][0]["data"] == "QUJD"
    assert "QUJD" not in str(second.entries) and "/a.png" in str(second.entries)
    assert "QUJD" not in str(rig.journal.entries) and "QUJD" not in str(rig.events)


FILE = "demo.txt"


async def edited(*steps: Any, files: MemoryFiles) -> Rig:
    return await yes(*steps, Say("好"), tools=[], files=files).run()


async def test_a_file_can_only_be_replaced_by_someone_who_has_seen_it() -> None:
    files = MemoryFiles({FILE: "一\n二\n"})
    rig = await edited(
        asks(call("blind", "write_file", file_path=FILE, content="新")),
        asks(call("read", "read_file", file_path=FILE)),
        asks(call("seen", "write_file", file_path=FILE, content="新")),
        asks(call("again", "write_file", file_path=FILE, content="更新")),
        files=files,
    )
    assert rig.outcomes() == {"blind": "not_run", "read": "done", "seen": "done", "again": "done"}
    assert files.files["/demo.txt"] == "更新"


async def test_a_file_someone_else_changed_is_not_overwritten() -> None:
    files = MemoryFiles({FILE: "一"})
    rig = Rig(
        Script(
            asks(call("read", "read_file", file_path=FILE)),
            lambda _request: (
                files.files.update({"/demo.txt": "别人的"})
                or asks(call("write", "write_file", file_path=FILE, content="我的"))
            ),
            Say("好"),
        ),
        files=files,
    )
    await rig.run()
    assert rig.outcomes()["write"] == "not_run" and "变了" in rig.results()["write"][1]
    assert files.files["/demo.txt"] == "别人的"


async def test_an_edit_is_redone_on_the_newest_version() -> None:
    files = MemoryFiles({FILE: "甲 乙"})
    others = ["甲 乙 丙"]

    def sneak(path: str) -> None:
        if others:
            files.files[path] = others.pop()

    files.before_write = sneak
    rig = await edited(
        asks(call("e", "edit_file", file_path=FILE, old_string="甲", new_string="丁")), files=files
    )
    assert rig.outcomes() == {"e": "done"} and files.files["/demo.txt"] == "丁 乙 丙"


async def test_a_huge_result_goes_to_a_file() -> None:
    files = MemoryFiles()
    long = "\n".join(f"第 {n} 行 " + "字" * 50 for n in range(2_000))
    rig = yes(asks(call("a", "look")), Say("好"), tools=[reader(answer=long)], files=files)
    rig.caps["context"] = ContextPorts(store=files)
    await rig.run()
    kept = rig.results()["a"][1]
    assert "/large_tool_results/a" in kept and len(kept) < 5_000
    assert files.files["/large_tool_results/a"] == long
    assert rig.of(EventType.TOOL_COMPLETED)[0]["result"] == kept
