from __future__ import annotations

from collections.abc import Iterable, Sequence
from uuid import UUID

from atlas_engine.contracts import CallStatus
from atlas_engine.contracts.calls import CallRecord, CallResult, ToolCall
from atlas_engine.contracts.journal import Started
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import ToolCallRow

__all__ = ["CallRepository"]


def _record(row: ToolCallRow) -> CallRecord:
    return CallRecord(
        ToolCall(row.call_id, row.tool, dict(row.args), row.broken or "", row.position),
        status=CallStatus(row.status),
        changes=row.changes,
        mark=row.mark,
        result=CallResult.from_json(row.result) if row.result is not None else None,
    )


class CallRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def of_run(self, run_id: UUID) -> list[CallRecord]:
        stmt = (
            select(ToolCallRow)
            .where(ToolCallRow.run_uuid == run_id)
            .order_by(ToolCallRow.position, ToolCallRow.id)
        )
        return [_record(row) for row in (await self._session.execute(stmt)).scalars()]

    async def open(self, run_id: UUID, thread_id: UUID, records: Sequence[CallRecord]) -> None:
        if not records:
            return
        self._session.add_all(
            ToolCallRow(
                run_uuid=run_id,
                thread_uuid=thread_id,
                call_id=record.call.id,
                position=record.call.position,
                tool=record.call.name,
                args=record.call.args,
                broken=record.call.broken or None,
                changes=record.changes,
            )
            for record in records
        )
        await self._session.flush()

    async def progress(
        self, run_id: UUID, started: Sequence[Started], finished: Sequence[CallResult]
    ) -> None:
        ids = [*(item.call_id for item in started), *(result.call_id for result in finished)]
        if not ids:
            return
        stmt = select(ToolCallRow).where(
            ToolCallRow.run_uuid == run_id, ToolCallRow.call_id.in_(ids)
        )
        rows = {row.call_id: row for row in (await self._session.execute(stmt)).scalars()}
        for item in started:
            row = rows[item.call_id]
            row.status = CallStatus.STARTED
            row.mark = dict(item.mark) if item.mark else None
        for result in finished:
            row = rows[result.call_id]
            row.status, row.result = CallStatus.DONE, result.to_json()
        await self._session.flush()

    async def settle(self, run_id: UUID, call_ids: Iterable[str]) -> None:
        ids = list(call_ids)
        if ids:
            await self._session.execute(
                delete(ToolCallRow).where(
                    ToolCallRow.run_uuid == run_id, ToolCallRow.call_id.in_(ids)
                )
            )
