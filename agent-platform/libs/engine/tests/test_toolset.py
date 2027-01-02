from __future__ import annotations

from typing import Any

import pytest
from atlas_engine.contracts import EngineError
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import ModelSpec, SubAgentSpec
from atlas_engine.kernel.loop import End
from atlas_engine.kernel.tools.files import FILE_TOOLS
from atlas_engine.runtime import ContextPorts
from harness import FakeSandbox, MemoryFiles, Rig, Say, Script, Spawner, asks, call, reader

FILES = set(FILE_TOOLS)
WRITER = SubAgentSpec("写稿", "只写", "你写稿", ModelSpec("demo"))


async def offered(*picked: str) -> set[str]:
    sandbox = FakeSandbox() if "bash" in picked else None
    rig = Rig(Script(Say("好")), files=MemoryFiles(), sandbox=sandbox)
    rig.spec["tool_names"] = picked
    await rig.run()
    return {tool.name for tool in rig.model.requests[0].tools}


@pytest.mark.parametrize(
    ("picked", "there", "gone"),
    [
        pytest.param((), set(), FILES | {"execute", "task", "write_todos"}, id="什么都没勾"),
        pytest.param(("filesystem",), FILES, {"execute"}, id="只勾文件"),
        pytest.param(("bash",), {"execute"}, FILES, id="只勾命令"),
        pytest.param(("filesystem", "bash"), FILES | {"execute"}, set(), id="都勾"),
    ],
)
async def test_only_what_was_picked_is_offered(
    picked: tuple[str, ...], there: set[str], gone: set[str]
) -> None:
    names = await offered(*picked)
    assert there <= names and not names & (gone | {"ls", "glob", "grep"})


async def test_a_tool_that_was_not_picked_cannot_be_called() -> None:
    files = MemoryFiles()
    rig = Rig(
        Script(asks(call("w", "write_file", file_path="/x.txt", content="hi")), Say("好")),
        files=files,
    )
    rig.spec["tool_names"] = ()
    await rig.run()
    assert rig.end is End.FINISHED and not files.files
    assert rig.outcomes() == {"w": "not_run"}


async def test_picking_subagents_offers_them_by_name() -> None:
    rig = Rig(Script(Say("好")))
    rig.spec["subagents"] = (WRITER,)
    await rig.run()
    [task] = [tool for tool in rig.model.requests[0].tools if tool.name == "task"]
    assert "- 写稿 [persistent]: 只写" in task.description


async def test_every_file_change_is_reported_to_the_page() -> None:
    steps = [
        asks(call("w", "write_file", file_path="/a.md", content="甲乙")),
        asks(call("e", "edit_file", file_path="/a.md", old_string="甲", new_string="丙丁")),
        asks(call("d", "delete", file_path="/a.md")),
    ]
    rig = await Rig(Script(*steps, Say("好")), files=MemoryFiles()).run()
    written = rig.of(EventType.FILE_WRITTEN)
    assert written == [{"path": "/a.md", "size_bytes": 6}, {"path": "/a.md", "size_bytes": 9}]
    rig.decide("d", status="approved")
    await rig.run()
    assert rig.of(EventType.FILE_DELETED) == [{"path": "/a.md"}]


async def test_a_child_is_only_made_after_it_is_allowed() -> None:
    brief = call("t", "task", description="写稿", prompt="写三段", subagent_type="写稿")
    rig = Rig(Script(asks(brief), Say("好")), mode="manual")
    rig.spec["subagents"] = (WRITER,)
    await rig.run()
    assert rig.end is End.SUSPENDED and not rig.spawner.children
    rig.decide("t", status="approved")
    await rig.run()
    assert rig.end is End.SUSPENDED and rig.spawner.children == {"child-t": ("写稿", "写三段")}
    assert rig.waits["t"] == {"reason": "subagent", "token": "child-t"}


async def test_a_child_that_cannot_be_made_is_a_failed_call_not_a_failed_run() -> None:
    class Full(Spawner):
        async def spawn(self, name: str, task: str, *, call_id: str, **_about: Any) -> str:
            raise EngineError("子智能体已经派满了")

    brief = call("t", "task", description="写稿", prompt="写三段", subagent_type="写稿")
    rig = Rig(Script(asks(brief), Say("好")), spawner=Full())
    rig.spec["subagents"] = (WRITER,)
    await rig.run()
    assert rig.end is End.FINISHED and rig.outcomes() == {"t": "failed"}
    assert "派满了" in rig.results()["t"][1]


def heavy(files: MemoryFiles | None, **limits: int) -> Rig:
    sizes = {"a": 300, "b": 3_000, "c": 900}
    tools = [reader(name, answer=f"{name}开头" + "字" * size) for name, size in sizes.items()]
    rig = Rig(Script(asks(*(call(name, name) for name in sizes)), Say("好")), tools=tools)
    rig.caps["context"] = ContextPorts(store=files, **limits)
    return rig


async def test_when_a_batch_is_too_big_the_largest_goes_first() -> None:
    files = MemoryFiles()
    rig = await heavy(files, batch_limit_tokens=1_200).run()
    assert list(files.files) == ["/large_tool_results/b"]
    assert "总量过大" in rig.results()["b"][1]
    assert rig.results()["c"][1] == "c开头" + "字" * 900


async def test_with_nowhere_to_keep_it_a_long_result_is_cut() -> None:
    rig = await heavy(None, result_limit_tokens=1_000).run()
    cut = rig.results()["b"][1]
    assert "没能保存完整内容" in cut and "省略中间" in cut and len(cut) < 1_500


async def test_a_command_with_a_long_output_is_kept_in_a_file() -> None:
    files = MemoryFiles()
    shell = FakeSandbox({"make": "一行输出\n" * 20_000})
    rig = Rig(Script(asks(call("x", "execute", command="make")), Say("好")), sandbox=shell)
    rig.caps["context"] = ContextPorts(store=files, offload_dir="/data/t1/results")
    await rig.run()
    rig.decide("x", status="approved")
    await rig.run()
    assert rig.end is End.FINISHED and "/data/t1/results/x" in files.files


async def test_reading_a_file_is_never_sent_to_another_file() -> None:
    files = MemoryFiles({"/long.txt": "很长的一行\n" * 1_500})
    steps = asks(call("r", "read_file", file_path="/long.txt"))
    rig = Rig(Script(steps, Say("好")), files=files)
    rig.caps["context"] = ContextPorts(store=files, result_limit_tokens=1_000)
    await rig.run()
    assert list(files.files) == ["/long.txt"]
