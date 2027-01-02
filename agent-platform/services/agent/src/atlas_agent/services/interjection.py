from __future__ import annotations

from typing import Any
from uuid import UUID, uuid5

from atlas_base import uuid7
from atlas_servicekit import affected
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import PendingInput, Run
from ..errors import Conflict, NotFound, ThreadLocked
from ..i18n import t
from ..repositories.ledger import LedgerRepository
from ..repositories.pending_input import PendingInputRepository
from ..repositories.run_record import RunRecordRepository
from ..schemas.run import PendingInputList, PendingInputOut, RunAccepted

__all__ = ["MOST_WAITING", "Interjections"]

MOST_WAITING = 20


class Interjections:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._inputs = PendingInputRepository(session)

    async def add(
        self, thread_id: UUID, content: list[dict[str, Any]], *, by: UUID | None, key: str | None
    ) -> RunAccepted | None:
        run = await RunRecordRepository(self._session).lock_unfinished(thread_id)
        if run is None:
            return None
        if by is None or run.created_by_uuid != by:
            busy = t("chat.busy")
            raise ThreadLocked(busy, thread_id=str(thread_id), run_id=str(run.run_uuid))
        input_id = uuid5(run.run_uuid, key) if key else uuid7()
        if not (key and await self._known(input_id)):
            if await self._inputs.waiting(run.run_uuid) >= MOST_WAITING:
                raise Conflict(t("chat.tooManyInputs", most=MOST_WAITING))
            await self._inputs.add(
                input_id=input_id, thread_id=thread_id, run_id=run.run_uuid, content=content, by=by
            )
        await self._session.commit()
        return _accepted(run, input_id)

    async def _known(self, input_id: UUID) -> bool:
        return (
            await self._inputs.get(input_id) is not None
            or await LedgerRepository(self._session).get(input_id) is not None
        )

    async def of_thread(self, thread_id: UUID) -> PendingInputList:
        rows = await self._inputs.of_thread(thread_id)
        return PendingInputList(data=[_out(row) for row in rows])

    async def change(
        self, thread_id: UUID, input_id: UUID, content: list[dict[str, Any]]
    ) -> PendingInputOut:
        if not affected(await self._inputs.change(thread_id, input_id, content)):
            raise Conflict(t("chat.inputTaken"), input_id=str(input_id))
        row = await self._inputs.get(input_id)
        assert row is not None
        shown = _out(row)
        await self._session.commit()
        return shown

    async def withdraw(self, thread_id: UUID, input_id: UUID) -> None:
        if not affected(await self._inputs.remove(thread_id, input_id)):
            if await LedgerRepository(self._session).get(input_id) is not None:
                raise Conflict(t("chat.inputTaken"), input_id=str(input_id))
            raise NotFound(t("chat.inputMissing"), input_id=str(input_id))
        await self._session.commit()


def _accepted(run: Run, input_id: UUID) -> RunAccepted:
    return RunAccepted(run_id=run.run_uuid, message_id=input_id, status="waiting")


def _out(row: PendingInput) -> PendingInputOut:
    return PendingInputOut(
        id=row.input_uuid,
        run_id=row.run_uuid,
        content=row.content,
        status=row.status,
        created_at=row.created_at,
    )
