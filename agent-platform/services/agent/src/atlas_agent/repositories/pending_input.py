from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_servicekit import affected
from sqlalchemy import Result, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import InputStatus, PendingInput
from ..db.session import fetch_one

__all__ = ["PendingInputRepository"]


class PendingInputRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(
        self,
        *,
        input_id: UUID,
        thread_id: UUID,
        run_id: UUID,
        content: list[dict[str, Any]],
        by: UUID,
    ) -> None:
        self._session.add(
            PendingInput(
                input_uuid=input_id,
                thread_uuid=thread_id,
                run_uuid=run_id,
                created_by_uuid=by,
                content=content,
            )
        )
        await self._session.flush()

    async def get(self, input_id: UUID) -> PendingInput | None:
        return await fetch_one(self._session, PendingInput, PendingInput.input_uuid == input_id)

    async def waiting(self, run_id: UUID) -> int:
        stmt = select(func.count()).where(
            PendingInput.run_uuid == run_id, PendingInput.status == "waiting"
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def of_thread(self, thread_id: UUID) -> list[PendingInput]:
        stmt = (
            select(PendingInput)
            .where(PendingInput.thread_uuid == thread_id)
            .order_by(PendingInput.id)
        )
        return list((await self._session.execute(stmt)).scalars())

    async def change(
        self, thread_id: UUID, input_id: UUID, content: list[dict[str, Any]]
    ) -> Result[Any]:
        return await self._session.execute(
            update(PendingInput)
            .where(
                PendingInput.thread_uuid == thread_id,
                PendingInput.input_uuid == input_id,
                PendingInput.status == "waiting",
            )
            .values(content=content)
        )

    async def remove(self, thread_id: UUID, input_id: UUID) -> Result[Any]:
        return await self._session.execute(
            delete(PendingInput).where(
                PendingInput.thread_uuid == thread_id, PendingInput.input_uuid == input_id
            )
        )

    async def take(self, run_id: UUID) -> list[PendingInput]:
        return await self._take(run_id, "waiting")

    async def take_returned(self, run_id: UUID) -> list[PendingInput]:
        return await self._take(run_id, "returned")

    async def _take(self, run_id: UUID, status: InputStatus) -> list[PendingInput]:
        stmt = (
            select(PendingInput)
            .where(PendingInput.run_uuid == run_id, PendingInput.status == status)
            .order_by(PendingInput.id)
            .with_for_update()
        )
        rows = list((await self._session.execute(stmt)).scalars())
        if rows:
            await self._session.execute(
                delete(PendingInput).where(PendingInput.id.in_([row.id for row in rows]))
            )
        return rows

    async def give_back(self, run_id: UUID) -> int:
        result = await self._session.execute(
            update(PendingInput)
            .where(PendingInput.run_uuid == run_id, PendingInput.status == "waiting")
            .values(status="returned")
        )
        return affected(result)
