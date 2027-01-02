from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date
from itertools import pairwise
from typing import Any

from atlas_engine.contracts.capability import SelectionResult
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.ledger import EntryKind
from atlas_engine.contracts.model import ModelRequest
from atlas_engine.contracts.skills import SkillRef
from atlas_engine.contracts.spec import SkillRefSpec
from atlas_engine.kernel.loop import End
from atlas_engine.runtime import ContextPorts
from harness import TRAITS, MemoryFiles, Rig, Say, Script, asks, call, reader
from test_context import SMALL, Writer, looks


def only_added(requests: list[ModelRequest]) -> bool:
    return all(
        later.system == earlier.system
        and later.tools == earlier.tools
        and list(later.entries)[: len(earlier.entries)] == list(earlier.entries)
        for earlier, later in pairwise(requests)
    )


async def turns(rig: Rig, *changes: Callable[[dict[str, Any]], Any]) -> Rig:
    await rig.run()
    for change in changes:
        change(rig.caps)
        rig.journal.state.clear()
        rig.ask("再来")
        await rig.run()
        assert rig.end is End.FINISHED, rig.last
    return rig


def sets(**about: Any) -> Callable[[dict[str, Any]], Any]:
    return lambda caps: caps.update(about)


async def test_what_changes_is_added_at_the_end() -> None:
    rig = Rig(Script(*(Say("好") for _ in range(6))), tools=[reader()])
    rig.caps.update(today=date(2027, 1, 2), instructions="说中文", memory="用户喜欢先给结论")
    await turns(
        rig,
        sets(today=date(2027, 1, 3)),
        sets(instructions="说英文"),
        sets(instructions=None),
        sets(),
    )
    requests = rig.model.requests
    assert only_added(requests)
    assert "今天是 2027-01-02" in requests[0].system and "用户喜欢先给结论" in requests[0].system
    told = [str(entry.content) for entry in requests[-1].entries if entry.kind is EntryKind.NOTICE]
    assert len(told) == 3
    assert "今天是 2027-01-03（星期日）。" in told[0]
    assert "以这次为准" in told[1] and "说英文" in told[1]
    assert "「持久指令」已经不适用了" in told[2]


async def test_a_new_version_or_model_starts_over() -> None:
    rig = Rig(Script(Say("好"), Say("好"), Say("好")))
    await rig.run()
    rig.caps["instructions"] = "新的"
    rig.ask("再来")
    start = rig.start
    rig.start = lambda: replace(start(), version="v2")  # type: ignore[method-assign]
    await rig.run()
    assert "新的" in rig.model.requests[1].system
    assert not [e for e in rig.model.requests[1].entries if e.kind is EntryKind.NOTICE]
    rig.model.traits = replace(TRAITS, name="other")
    rig.ask("再来")
    await rig.run()
    assert rig.journal.opening is not None and rig.journal.opening.model == "other"


class Pool:
    size = 2

    def __init__(self) -> None:
        self.opened: set[str] = set()

    def prompt(self) -> str:
        return "还没加载的工具：mail__send、web__get"

    def loaded(self) -> str:
        return ""

    def hidden(self, tool: str) -> bool:
        return tool in ("mail__send", "web__get") and tool not in self.opened

    def touch(self, tool: str) -> None: ...

    async def search(self, need: str) -> SelectionResult:
        self.opened.add("web__get")
        return SelectionResult(f"已加载 web__get（{need}）", {"picked": 1})

    async def claim(self, tool: str) -> SelectionResult:
        self.opened.add(tool)
        return SelectionResult(f"{tool} 还没加载，现在加载好了，请重新开单")


async def test_a_tool_loaded_on_the_way_is_announced_not_rewritten() -> None:
    model = Script(
        asks(call("s", "tool_search", need="查网页")),
        asks(call("g", "web__get", n=1)),
        Say("好"),
    )
    rig = Rig(model, tools=[reader("web__get"), reader("mail__send")])
    rig.caps["pool"] = Pool()
    await rig.run()
    assert rig.end is End.FINISHED and only_added(model.requests)
    assert "web__get" not in {tool.name for tool in model.requests[0].tools}
    added = [
        block
        for entry in model.requests[1].entries
        for block in entry.content
        if block.get("type") == "tools_added"
    ]
    assert [tool["name"] for tool in added[0]["tools"]] == ["web__get"]
    assert rig.outcomes() == {"s": "done", "g": "done"}
    assert rig.of(EventType.STAGE_COMPLETED)[0]["picked"] == 1


async def test_calling_a_tool_that_is_not_loaded_loads_it() -> None:
    rig = Rig(
        Script(asks(call("a", "web__get")), asks(call("b", "web__get")), Say("好")),
        tools=[reader("web__get")],
    )
    rig.caps["pool"] = Pool()
    await rig.run()
    assert rig.outcomes() == {"a": "not_run", "b": "done"}


async def test_a_tool_taken_away_is_said_so() -> None:
    rig = Rig(Script(Say("好"), asks(call("a", "look")), Say("好")), tools=[reader()])
    await rig.run()
    rig.tools = []
    rig.ask("再来")
    await rig.run()
    assert "不能用了" in str(rig.model.requests[1].entries)
    assert "不要再试" in rig.results()["a"][1]


async def test_compacting_fetches_memory_again_and_starts_over() -> None:
    async def refresh() -> str:
        return "新的记忆"

    files = MemoryFiles()
    steps = [looks(f"c{n}") for n in range(6)]
    rig = Rig(
        Script(*steps, looks("c6", 15_000), Say("好"), traits=SMALL), files=files, tools=[reader()]
    )
    rig.caps.update(
        memory="旧的记忆",
        context=ContextPorts(store=files, summarize=Writer(), refresh_memory=refresh),
    )
    await rig.run()
    assert rig.end is End.FINISHED
    assert "旧的记忆" in rig.model.requests[0].system
    assert "新的记忆" in rig.model.requests[-1].system
    assert "旧的记忆" not in rig.model.requests[-1].system
    assert rig.journal.opening is not None and "新的记忆" in rig.journal.opening.system


async def test_skills_are_listed_and_reported_when_read() -> None:
    path = "/data/skills/report/3/SKILL.md"
    files = MemoryFiles({path: "# 写周报"})
    rig = Rig(Script(asks(call("a", "read_file", file_path=path)), Say("好")), files=files)
    rig.spec["skills"] = (SkillRefSpec("report", 3),)
    rig.caps["skills"] = [SkillRef(name="report", description="写周报", path=path)]
    await rig.run()
    assert path in rig.model.requests[0].system
    assert rig.of(EventType.SKILL_LOADED) == [{"slug": "report", "version": 3, "call_id": "a"}]


async def test_the_opening_is_the_same_in_every_approval_mode() -> None:
    seen = []
    for mode in ("plan", "manual", "auto"):
        rig = Rig(Script(Say("好")), tools=[reader()], files=MemoryFiles(), mode=mode)
        rig.caps["today"] = date(2026, 11, 21)
        seen.append((await rig.run()).model.requests[0])
    plan, manual, auto = seen
    assert plan.system == manual.system == auto.system
    assert plan.tools == manual.tools == auto.tools
    assert "exit_plan_mode" in {tool.name for tool in auto.tools}
    assert "规划模式" in str(plan.entries[-1]) and "规划模式" not in str(auto.entries)


async def test_today_is_told_once_and_again_when_the_day_changes() -> None:
    rig = Rig(Script(Say("好"), Say("好")))
    rig.caps["today"] = date(2026, 11, 21)
    await rig.run()
    first = rig.model.requests[0]
    assert "2026-11-21（星期六）" in first.system + str(first.entries)
    rig.ask("第二天")
    rig.caps["today"] = date(2026, 11, 22)
    await rig.run()
    second = rig.model.requests[1]
    assert second.system == first.system and "2026-11-22（星期日）" in str(second.entries)
