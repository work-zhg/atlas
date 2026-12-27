from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from atlas_agent.providers.filesystem.base import MemoryFilesystem
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import AgentSpec, LimitSpec, ModelSpec
from langchain_core.messages import AIMessageChunk

from tests.graphs import build_graph
from tests.graphs import run_agent as run

from .fakes import TurnModel, tool_call_chunk

RUN_ID = UUID("66666666-6666-6666-6666-666666666666")

NOT_A_TOOL = "not a valid tool"


def _spec(tools: tuple[str, ...], **over: Any) -> AgentSpec:
    base: dict[str, Any] = {
        "slug": "gated",
        "name": "门禁",
        "system_prompt": "p",
        "model": ModelSpec(model="claude-sonnet-5"),
        "tool_names": tools,
        "limits": LimitSpec(timeout_s=20),
    }
    base.update(over)
    return AgentSpec(**base)


async def _call_tool(spec: AgentSpec, tool: str, args: str, **hook_kw: Any) -> str:
    from atlas_agent.providers.filesystem.base import MemoryFilesystem

    if "filesystem" in spec.tool_names and "filesystem" not in hook_kw:
        hook_kw["filesystem"] = MemoryFilesystem()
    model = TurnModel(
        scripts=[
            [tool_call_chunk(tool, args, "c1")],
            [AIMessageChunk(content="完")],
        ]
    )
    events = [
        e
        async for e in run(
            spec,
            run_id=RUN_ID,
            model=model,
            input_content="去",
            **hook_kw,
        )
    ]
    for event in events:
        if event.type in (
            EventType.TOOL_COMPLETED,
            EventType.TOOL_FAILED,
            EventType.SUBAGENT_FINISHED,
        ):
            return str(event.data.get("result", ""))
    return ""


async def test_write_file_absent_without_filesystem() -> None:
    result = await _call_tool(_spec(()), "write_file", '{"file_path":"/x.txt","content":"hi"}')
    assert NOT_A_TOOL in result, f"未勾 filesystem 却能写文件：{result[:80]}"


async def test_ls_absent_without_filesystem() -> None:
    result = await _call_tool(_spec(()), "ls", '{"path":"/"}')
    assert NOT_A_TOOL in result


async def test_write_file_works_when_picked() -> None:
    result = await _call_tool(
        _spec(("filesystem",)), "write_file", '{"file_path":"/x.txt","content":"hi"}'
    )
    assert NOT_A_TOOL not in result
    assert "/x.txt" in result


async def test_file_written_event_still_flows() -> None:
    model = TurnModel(
        scripts=[
            [tool_call_chunk("write_file", '{"file_path":"/y.txt","content":"数据"}', "c1")],
            [AIMessageChunk(content="完")],
        ]
    )
    events = [
        e
        async for e in run(
            _spec(("filesystem",)),
            run_id=RUN_ID,
            model=model,
            input_content="去",
            filesystem=MemoryFilesystem(),
        )
    ]
    written = [e.data["path"] for e in events if e.type is EventType.FILE_WRITTEN]
    assert "/y.txt" in written


class _ApproveAll:
    async def check(self, **_: Any) -> str:
        return "approved"


async def test_editing_and_deleting_a_file_are_reported() -> None:
    edit = '{"file_path":"/y.txt","old_string":"数据","new_string":"新数据"}'
    model = TurnModel(
        scripts=[
            [tool_call_chunk("write_file", '{"file_path":"/y.txt","content":"数据"}', "c1")],
            [tool_call_chunk("edit_file", edit, "c2")],
            [tool_call_chunk("delete", '{"file_path":"/y.txt"}', "c3")],
            [AIMessageChunk(content="完")],
        ]
    )
    events = [
        e
        async for e in run(
            _spec(("filesystem",)),
            run_id=RUN_ID,
            model=model,
            input_content="去",
            filesystem=MemoryFilesystem(),
            approvals=_ApproveAll(),
        )
    ]
    files = [
        (e.type, e.data)
        for e in events
        if e.type in (EventType.FILE_WRITTEN, EventType.FILE_DELETED)
    ]
    assert files == [
        (EventType.FILE_WRITTEN, {"path": "/y.txt", "size_bytes": 6}),
        (EventType.FILE_WRITTEN, {"path": "/y.txt", "size_bytes": 9}),
        (EventType.FILE_DELETED, {"path": "/y.txt"}),
    ]


async def test_execute_absent_without_sandbox() -> None:
    result = await _call_tool(_spec(()), "execute", '{"command":"ls"}')
    assert NOT_A_TOOL in result, f"execute 泄漏：{result[:80]}"


async def test_execute_absent_even_with_filesystem() -> None:
    result = await _call_tool(_spec(("filesystem",)), "execute", '{"command":"ls"}')
    assert NOT_A_TOOL in result, f"execute 混进了 filesystem 白名单：{result[:80]}"


async def test_search_replaces_ls_glob_grep() -> None:
    spec = _spec(("filesystem",))
    got = await _call_tool(spec, "search", '{"prefix": ""}')
    assert "not found" not in got.lower()

    for gone in ("ls", "glob", "grep"):
        assert "Error:" in await _call_tool(spec, gone, "{}")


async def test_search_does_not_claim_content_search() -> None:
    from atlas_engine.kernel.middleware.filesystem import SEARCH_TOOL_DESCRIPTION

    assert "does not search file contents" in SEARCH_TOOL_DESCRIPTION
    assert "execute" in SEARCH_TOOL_DESCRIPTION


def test_bash_alone_is_supported() -> None:
    from atlas_engine.runtime.tool_registry import TOOL_REGISTRY

    assert TOOL_REGISTRY.unsupported(_spec(("bash",))) == []
    assert TOOL_REGISTRY.unsupported(_spec(("bash", "filesystem"))) == []


def test_filesystem_and_sandbox_middlewares_are_independent() -> None:
    from atlas_engine.kernel.middleware.filesystem import FilesystemMiddleware
    from atlas_engine.kernel.middleware.sandbox import SandboxMiddleware

    fs = FilesystemMiddleware(filesystem=MemoryFilesystem())
    assert [t.name for t in fs.tools] == [
        "read_file",
        "write_file",
        "edit_file",
        "delete",
        "search",
    ]

    class _Box:
        id = "probe"

        def execute(self, command, *, timeout=None, cwd=None):
            raise NotImplementedError

        async def aexecute(self, command, **kw):
            raise NotImplementedError

    assert [t.name for t in SandboxMiddleware(sandbox=_Box()).tools] == ["execute"]


async def test_the_model_sees_execute_when_a_sandbox_is_configured() -> None:
    from uuid import uuid4

    bound: list[list[str]] = []

    class _Recorder(TurnModel):
        def bind_tools(self, tools, **kwargs):  # type: ignore[no-untyped-def]
            bound.append(sorted(getattr(t, "name", None) or t["name"] for t in tools))
            return self

    class _Box:
        id = "probe"

        def execute(self, command, *, timeout=None):  # type: ignore[no-untyped-def]
            raise NotImplementedError

        async def aexecute(self, command, *, timeout=None):  # type: ignore[no-untyped-def]
            raise NotImplementedError

    model = _Recorder(scripts=[[AIMessageChunk(content="好")]])
    async for _ in run(
        _spec(("filesystem", "bash")),
        run_id=uuid4(),
        model=model,
        input_content="跑一下",
        filesystem=MemoryFilesystem(),
        sandbox=_Box(),
    ):
        pass
    assert bound and "execute" in bound[0], bound

    bound.clear()
    model = _Recorder(scripts=[[AIMessageChunk(content="好")]])
    async for _ in run(
        _spec(("bash",)),
        run_id=uuid4(),
        model=model,
        input_content="跑一下",
        filesystem=MemoryFilesystem(),
        sandbox=_Box(),
    ):
        pass
    assert bound and "execute" in bound[0], bound
    assert not set(bound[0]) & {"read_file", "write_file", "edit_file", "delete", "search"}


@pytest.mark.parametrize(("tools", "installed"), [([], False), (["read_file"], True)])
def test_file_middleware_installed_only_with_file_tools(
    monkeypatch: pytest.MonkeyPatch, tools: list[str], installed: bool
) -> None:
    from atlas_engine.runtime import assemble

    built: list[Any] = []
    real = assemble.FilesystemMiddleware

    def spy(*args: Any, **kwargs: Any) -> Any:
        built.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(assemble, "FilesystemMiddleware", spy)
    build_graph(
        _spec(("filesystem",) if tools else ()),
        TurnModel(scripts=[]),
        filesystem=MemoryFilesystem(),
    )
    assert bool(built) is installed
