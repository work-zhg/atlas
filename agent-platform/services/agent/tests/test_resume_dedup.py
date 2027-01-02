from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import Any, ClassVar
from uuid import UUID, uuid4

import pytest
from atlas_agent.approval import service as approval_service
from atlas_agent.executor.loading import SegmentLoader, waits_of
from atlas_agent.executor.scheduling import RunWorker
from atlas_engine.contracts.calls import CallRecord, CallResult, CallStatus, ToolCall

AP_1 = str(uuid4())
AP_2 = str(uuid4())


def _call(call_id: str, *, done: bool = False) -> CallRecord:
    record = CallRecord(ToolCall(call_id, "execute", {}), changes=True)
    if not done:
        return record
    return replace(record, status=CallStatus.DONE, result=CallResult(call_id, "execute", "好"))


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


async def _left(waiting_on: Any, *calls: CallRecord) -> tuple[dict[str, Any], dict[str, Any]]:
    run = SimpleNamespace(run_uuid=uuid4(), waiting_on=waiting_on)
    waits = waits_of(run, calls)  # type: ignore[arg-type]
    return waits, await SegmentLoader()._decided(_NoRows(), waits)  # type: ignore[arg-type]


class _NoRows:
    async def execute(self, _statement: Any) -> Any:
        return SimpleNamespace(scalars=lambda: [], all=lambda: [])


def _waiting(**tokens: str) -> dict[str, dict[str, str]]:
    return {call_id: {"reason": "approval", "token": token} for call_id, token in tokens.items()}


async def test_second_resume_drops_waits_that_already_have_a_result(approvals: Any) -> None:
    approvals.rows = {AP_1: "approved", AP_2: "approved"}
    waits, decided = await _left(_waiting(c1=AP_1, c2=AP_2), _call("c1", done=True), _call("c2"))
    assert waits == _waiting(c2=AP_2)
    assert decided == {AP_2: {"status": "approved"}}


async def test_only_settled_approvals_go_into_decisions(approvals: Any) -> None:
    approvals.rows = {AP_1: "pending"}
    waits, decided = await _left(_waiting(c1=AP_1, c2=AP_2), _call("c1"), _call("c2"))
    assert set(waits) == {"c1", "c2"}
    assert decided == {AP_2: {"status": "failed"}}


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
