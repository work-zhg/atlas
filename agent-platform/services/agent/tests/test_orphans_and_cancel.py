from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from atlas_agent.errors import Conflict
from atlas_agent.services.run import RunService
from atlas_agent.settings import get_settings


class _Runs:
    def __init__(self, status: str, children: list[UUID], **nested: list[UUID]) -> None:
        self.run = SimpleNamespace(
            run_uuid=uuid4(),
            thread_uuid=uuid4(),
            parent_run_uuid=None,
            status=status,
            awaiting_user=False,
            error_kind=None,
            error_message=None,
            problem=None,
            last_seq=0,
            input_tokens=0,
            output_tokens=0,
            cache_read_tokens=0,
            thinking_tokens=0,
            total_tokens=0,
            step_count=0,
            started_at=None,
            finished_at=None,
            created_at=datetime.now(UTC),
        )
        self.children: dict[UUID, list[UUID]] = {self.run.run_uuid: children}
        self.children.update({UUID(k): v for k, v in nested.items()})

    async def get(self, run_id: UUID) -> Any:
        return self.run

    async def unfinished_children_of(self, run_ids: Sequence[UUID]) -> list[UUID]:
        return [c for p in run_ids for c in self.children.get(p, [])]


class _Executor:
    def __init__(self) -> None:
        self.cancelled: list[UUID] = []

    async def cancel(self, run_id: UUID) -> None:
        self.cancelled.append(run_id)


class _Relay:
    def __init__(self) -> None:
        self.asked: list[UUID] = []

    async def request_cancel(self, run_id: UUID) -> None:
        self.asked.append(run_id)


def _service(runs: _Runs) -> tuple[RunService, _Executor]:
    executor = _Executor()
    service = RunService(None, None, get_settings(), executor)  # type: ignore[arg-type]
    service._runs = runs  # type: ignore[assignment]
    service._relay = _Relay()  # type: ignore[assignment]
    service._continuation = runs  # type: ignore[assignment]
    return service, executor


async def test_stopping_a_finished_parent_still_cancels_its_running_children() -> None:
    child = uuid4()
    runs = _Runs("interrupted", [child])
    service, executor = _service(runs)
    await service.cancel(runs.run.run_uuid)
    assert executor.cancelled == [child]


async def test_stopping_a_finished_run_without_children_is_still_a_conflict() -> None:
    runs = _Runs("succeeded", [])
    service, executor = _service(runs)
    with pytest.raises(Conflict):
        await service.cancel(runs.run.run_uuid)
    assert executor.cancelled == []


async def test_stopping_a_running_parent_cancels_it_and_its_children() -> None:
    child = uuid4()
    runs = _Runs("running", [child])
    service, executor = _service(runs)
    await service.cancel(runs.run.run_uuid)
    assert service._relay.asked == [runs.run.run_uuid]  # type: ignore[attr-defined]
    assert executor.cancelled == [child, runs.run.run_uuid]


async def test_stopping_cancels_the_whole_subtree() -> None:
    child, grandchild, great = uuid4(), uuid4(), uuid4()
    runs = _Runs("suspended", [child], **{str(child): [grandchild], str(grandchild): [great]})
    service, executor = _service(runs)
    await service.cancel(runs.run.run_uuid)
    assert executor.cancelled == [child, grandchild, great, runs.run.run_uuid]
