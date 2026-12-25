from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, ClassVar
from uuid import UUID, uuid4

import pytest
from atlas_agent.approval import service as approval_service
from atlas_agent.executor.scheduling import RunWorker
from atlas_agent.executor.segment import SegmentLoader
from atlas_engine.runtime.messages import map_messages
from atlas_engine.runtime.runner import Answer, EventFactory, _from_updates, _transcript_messages
from langchain_core.messages import AIMessage, ToolMessage

AP_1 = str(uuid4())
AP_2 = str(uuid4())


def _ai(*ids: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"id": i, "name": "execute", "args": {}} for i in ids])


def _events() -> EventFactory:
    return EventFactory(uuid4(), lambda: datetime.now(UTC), start_seq=0)


def test_runner_skips_results_of_settled_calls() -> None:
    chunk = {
        "tools": {
            "messages": [
                ToolMessage(content="old", tool_call_id="a", name="write_file"),
                ToolMessage(content="new", tool_call_id="b", name="execute"),
            ]
        }
    }
    out = _from_updates(chunk, _events(), 0, Answer(), frozenset({"a"}))
    assert [e.data["call_id"] for e in out] == ["b"]


def test_runner_reads_list_shaped_tool_updates() -> None:
    chunk = {
        "tools": [
            {"messages": [ToolMessage(content="old", tool_call_id="a", name="write_file")]},
            {"messages": [ToolMessage(content="ran", tool_call_id="b", name="execute")]},
            {"waiting_on": {"b": None}},
        ]
    }
    assert [m.tool_call_id for m in _transcript_messages(chunk)] == ["a", "b"]
    out = _from_updates(chunk, _events(), 0, Answer(), frozenset({"a"}))
    assert [e.data["call_id"] for e in out] == ["b"]


class _FakeApprovals:
    rows: ClassVar[dict[str, str]] = {}

    def __init__(self, _session: Any) -> None:
        pass

    async def get_many(self, approval_ids: Any) -> dict[UUID, Any]:
        return {
            i: SimpleNamespace(status=self.rows[str(i)], outcome=None)
            for i in approval_ids
            if str(i) in self.rows
        }


@pytest.fixture
def approvals(monkeypatch: pytest.MonkeyPatch) -> type[_FakeApprovals]:
    monkeypatch.setattr(approval_service, "ApprovalRepository", _FakeApprovals)
    _FakeApprovals.rows = {}
    return _FakeApprovals


async def _resume_state(waiting_on: Any, history: list[Any]) -> tuple[dict, dict]:
    run = SimpleNamespace(run_uuid=uuid4(), waiting_on=waiting_on)
    return await SegmentLoader().resume_state(None, run, map_messages(history))  # type: ignore[arg-type]


async def test_second_resume_drops_waits_that_already_have_a_result(approvals: Any) -> None:
    approvals.rows = {AP_1: "approved", AP_2: "approved"}
    history = [
        _ai("c1"),
        ToolMessage(content="first result", tool_call_id="c1"),
        _ai("c2"),
    ]
    waits = {
        "c1": {"reason": "approval", "token": AP_1},
        "c2": {"reason": "approval", "token": AP_2},
    }
    waiting_on, decisions = await _resume_state(waits, history)
    assert waiting_on == {"c2": {"reason": "approval", "token": AP_2}}
    assert decisions == {AP_2: {"status": "approved"}}


async def test_only_settled_approvals_go_into_decisions(approvals: Any) -> None:
    approvals.rows = {AP_1: "pending"}
    history = [_ai("c1", "c2")]
    waits = {
        "c1": {"reason": "approval", "token": AP_1},
        "c2": {"reason": "approval", "token": AP_2},
    }
    waiting_on, decisions = await _resume_state(waits, history)
    assert set(waiting_on) == {"c1", "c2"}
    assert decisions == {AP_2: {"status": "failed"}}


async def test_old_array_shaped_waiting_on_is_ignored(approvals: Any) -> None:
    assert await _resume_state([{"reason": "approval", "token": AP_1}], [_ai("c1")]) == ({}, {})


async def test_resubmit_keeps_strong_ref_to_new_task() -> None:
    import asyncio

    ex = RunWorker.__new__(RunWorker)
    ex._slots = {}
    ex.drainer = SimpleNamespace(started=False)  # type: ignore[assignment]
    release = asyncio.Event()

    async def guarded(
        run_id: object, slot: object, tenant: object, takeover: object = None, by: str = ""
    ) -> None:
        await release.wait()

    ex._guarded = guarded  # type: ignore[method-assign]

    rid = uuid4()
    ex._start(rid, None)
    first = ex._slots[rid]
    first.task.cancel()
    ex._start(rid, None)
    second = ex._slots[rid]
    await asyncio.sleep(0)
    assert ex._slots.get(rid) is second, "上一段的回调删掉了续跑段的引用"
    release.set()
    await second.task
    assert rid not in ex._slots
