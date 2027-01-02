from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from atlas_base import clipped
from atlas_engine.contracts import CallStatus, EntryKind, Outcome
from atlas_engine.contracts.calls import CallRecord, CallResult, results_entry
from atlas_engine.contracts.events import EventType, TraceEvent
from atlas_engine.contracts.ledger import Blocks, Entry, text_of
from atlas_engine.runtime import closed_results
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..approval import ApprovalService
from ..repositories.call import CallRepository
from ..repositories.event_archive import EventArchive
from ..repositories.ledger import LedgerRepository
from ..repositories.pending_input import PendingInputRepository
from ..repositories.run_record import RunRecordRepository
from ..repositories.skill_usage import SkillUsageRepository
from ..services.subagent import SubAgentResult
from .journal import EventPipeline, shown_input, take_inputs, until_written

__all__ = ["Ended", "RunLeftovers", "SegmentClosing"]

_STATUS = {
    EventType.RUN_FINISHED: "succeeded",
    EventType.RUN_FAILED: "failed",
    EventType.RUN_CANCELLED: "cancelled",
}


@dataclass
class Ended:
    usage: dict[str, int] = field(default_factory=dict)
    answer: Blocks = field(default_factory=list)
    keep_answer: bool = False


class RunLeftovers:
    @staticmethod
    async def clear(
        session: AsyncSession,
        run_id: UUID,
        thread_id: UUID,
        *,
        broke: bool,
        waits: Mapping[str, Any] | None = None,
    ) -> None:
        calls = CallRepository(session)
        if left := await calls.of_run(run_id):
            reports = await _reports(session, left, waits or {})
            results = [
                reports.get(result.call_id, result) for result in closed_results(left, broke=broke)
            ]
            await LedgerRepository(session).append(
                thread_id, [results_entry(results)], run_id=run_id
            )
            await calls.settle(run_id, [record.call.id for record in left])
        await ApprovalService(session).expire_run(run_id)
        await PendingInputRepository(session).give_back(run_id)


async def _reports(
    session: AsyncSession, left: list[CallRecord], waits: Mapping[str, Any]
) -> dict[str, CallResult]:
    tokens = {
        record.call.id: str(wait.get("token") or "")
        for record in left
        if record.status is CallStatus.OPEN
        and isinstance(wait := waits.get(record.call.id), dict)
        and wait.get("reason") == "subagent"
    }
    if not tokens:
        return {}
    found = await SubAgentResult.of(session, list(tokens.values()), stopping=True)
    names = {record.call.id: record.call.name for record in left}
    return {
        call_id: CallResult(
            call_id,
            names[call_id],
            found[token]["text"],
            Outcome.FAILED if found[token]["failed"] else Outcome.DONE,
        )
        for call_id, token in tokens.items()
    }


class SegmentClosing:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        *,
        instance: str,
        run_id: UUID,
        thread_id: UUID,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._instance = instance
        self._run_id = run_id
        self._thread_id = thread_id
        self._tried: TraceEvent | None = None

    async def hand_over(self, events: EventPipeline, ended: Ended) -> None:
        async with self._sessionmaker() as session:
            await RunRecordRepository(session).checkpoint(
                self._run_id,
                owner=self._instance,
                last_seq=events.last_seq,
                usage=ended.usage,
            )
            await EventArchive(session).archive_events(
                events.unarchived, thread_id=events.stream_thread_id
            )
            await session.commit()
        events.archived(len(events.unarchived))

    async def close(self, events: EventPipeline, ended: Ended) -> bool:
        async def write(again: bool) -> TraceEvent:
            return await self._close(events, ended, again=again)

        events.end = await until_written(write, what=f"run {self._run_id} 的结尾")
        events.archived(len(events.unarchived))
        return events.end.type is not EventType.INPUT_TAKEN

    async def _close(self, events: EventPipeline, ended: Ended, *, again: bool) -> TraceEvent:
        end = events.end
        assert end is not None
        async with self._sessionmaker() as session:
            if again and self._tried is not None and await self._written(session, end):
                return self._tried
            records = RunRecordRepository(session)
            if ended.keep_answer and text_of(ended.answer):
                await LedgerRepository(session).append(
                    self._thread_id, [Entry(EntryKind.REPLY, ended.answer)], run_id=self._run_id
                )
            if end.type is EventType.RUN_FINISHED:
                end = await self._heard_more(session, end, ended) or end
            if end.type is EventType.RUN_SUSPENDED:
                await records.suspend(
                    self._run_id,
                    last_seq=end.seq,
                    usage=ended.usage,
                    waiting_on=_waits(end),
                    owner=self._instance,
                )
            elif end.type is not EventType.INPUT_TAKEN:
                await self._finish(session, end, ended)
            await EventArchive(session).archive_events(
                [*events.unarchived, end], thread_id=events.stream_thread_id
            )
            if end.type in _STATUS:
                await SkillUsageRepository(session).record_run(
                    self._run_id,
                    succeeded=end.type is EventType.RUN_FINISHED,
                    day=datetime.now(UTC).date(),
                )
            await records.touch_thread(self._thread_id)
            self._tried = end
            await session.commit()
        return end

    async def _written(self, session: AsyncSession, end: TraceEvent) -> bool:
        known = await EventArchive(session).archived_thread_seqs(self._run_id, [end.thread_seq])
        return bool(known)

    async def _heard_more(
        self, session: AsyncSession, end: TraceEvent, ended: Ended
    ) -> TraceEvent | None:
        records = RunRecordRepository(session)
        await records.hold(self._run_id, owner=self._instance)
        taken = await take_inputs(session, self._thread_id, self._run_id)
        if not taken:
            return None
        await records.checkpoint(
            self._run_id,
            owner=self._instance,
            last_seq=end.seq,
            progressed=True,
            usage=ended.usage,
        )
        heard = {"inputs": [shown_input(row) for row in taken]}
        return end.model_copy(update={"type": EventType.INPUT_TAKEN, "data": heard})

    async def _finish(self, session: AsyncSession, end: TraceEvent, ended: Ended) -> None:
        status = _STATUS[end.type]
        kind, message = None, None
        if end.type is EventType.RUN_FAILED:
            kind = end.data.get("error_kind")
            said = end.data.get("message", "")
            message = clipped(said if isinstance(said, str) else str(said), 2000)
        await RunRecordRepository(session).finish(
            self._run_id,
            status=status,
            last_seq=end.seq,
            usage=ended.usage,
            error_kind=kind,
            error_message=message,
            owner=self._instance,
        )
        await RunLeftovers.clear(session, self._run_id, self._thread_id, broke=status == "failed")


def _waits(end: TraceEvent) -> dict[str, dict[str, str]]:
    return {
        str(wait["tool_call_id"]): {
            "reason": str(wait.get("reason", "")),
            "token": str(wait.get("token", "")),
        }
        for wait in end.data.get("waiting_on") or []
        if isinstance(wait, dict) and wait.get("tool_call_id")
    }
