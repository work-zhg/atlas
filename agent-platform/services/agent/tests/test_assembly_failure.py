from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from atlas_agent.executor.assembly import MemoryNotConfigured
from atlas_agent.executor.runtime import NativeRuntime
from atlas_agent.executor.segment_data import Segment
from atlas_agent.providers.mcp import MissingTool
from atlas_engine.contracts import InvalidSpec
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import AgentSpec, ModelSpec

SPEC = AgentSpec(
    slug="a",
    name="A",
    system_prompt="",
    model=ModelSpec(model="claude-sonnet-5"),
    tool_names=("mcp:github:search",),
)


class _FailingAssembly:
    def __init__(self, exc: BaseException) -> None:
        self._exc = exc

    async def with_models(self, prepared: Any, **_kw: Any) -> Any:
        return prepared

    async def with_platform_services(self, prepared: Any, **_kw: Any) -> Any:
        return prepared

    async def with_knowledge(self, prepared: Any, **_kw: Any) -> Any:
        return prepared

    async def with_pool(self, prepared: Any, **_kw: Any) -> Any:
        return prepared

    async def with_browser(self, prepared: Any, **_kw: Any) -> Any:
        return prepared

    async def capabilities(self, *_a: Any, **_kw: Any) -> Any:
        raise self._exc


async def _turn(exc: BaseException, *, start_seq: int = 0) -> list[Any]:
    runtime = NativeRuntime(assembly=_FailingAssembly(exc))  # type: ignore[arg-type]
    prepared = Segment(spec=SPEC, input_content="", thread=None, start_seq=start_seq)  # type: ignore[arg-type]
    return [
        e
        async for e in runtime.run_turn(
            prepared,  # type: ignore[arg-type]
            run_id=uuid.uuid4(),
            redis=None,  # type: ignore[arg-type]
            relay=None,  # type: ignore[arg-type]
            journal=None,  # type: ignore[arg-type]
            yielding=lambda: False,
        )
    ]


async def test_capability_error_becomes_visible_run_failed() -> None:
    events = await _turn(MissingTool("MCP server 'github' 上不存在工具：['search']"))

    assert [e.type for e in events] == [
        EventType.RUN_STARTED,
        EventType.STAGE_STARTED,
        EventType.RUN_FAILED,
    ]
    failed = events[-1]
    assert failed.ends_segment
    assert failed.data["error_kind"] == "capability_unavailable"
    assert "不存在工具" in failed.data["message"]
    assert failed.data["retryable"] is False
    assert events[0].data["agent_slug"] == "a"
    assert events[0].data["tools"] == ["mcp:github:search"]


async def test_existing_capability_errors_share_the_path() -> None:
    events = await _turn(MemoryNotConfigured("勾选了「记忆」但服务端未接入记忆服务"))
    assert events[-1].data["error_kind"] == "capability_unavailable"
    assert events[-1].data["message"] == "勾选了「记忆」但服务端未接入记忆服务"


async def test_engine_error_keeps_its_kind() -> None:
    events = await _turn(InvalidSpec("配置不合法", field="x"))
    assert events[-1].data["error_kind"] == "invalid_spec"
    assert events[-1].data["field"] == "x"


async def test_unexpected_error_does_not_leak_details() -> None:
    events = await _turn(KeyError("db_password=hunter2"))
    assert events[-1].data["error_kind"] == "internal_error"
    assert events[-1].data["message"] == "执行器内部错误"
    assert "hunter2" not in str(events[-1].data)


async def test_seq_continues_from_previous_segment() -> None:
    events = await _turn(MissingTool("x"), start_seq=7)
    assert [e.seq for e in events] == [8, 9, 10]


async def test_cancellation_is_not_turned_into_failure() -> None:
    with pytest.raises(asyncio.CancelledError):
        await _turn(asyncio.CancelledError())
