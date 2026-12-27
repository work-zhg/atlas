from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import exists, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Instruction, NodeSession

__all__ = ["SessionRepository"]


class SessionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, row: NodeSession | Instruction) -> None:
        self._session.add(row)

    async def of_nodes(self, node_uuids: Collection[UUID]) -> dict[UUID, NodeSession]:
        if not node_uuids:
            return {}
        rows = await self._session.scalars(
            select(NodeSession).where(NodeSession.node_uuid.in_(node_uuids))
        )
        return {ns.node_uuid: ns for ns in rows}

    async def by_thread(self, thread_id: str) -> NodeSession | None:
        return await self._session.scalar(
            select(NodeSession).where(NodeSession.atlas_thread_id == thread_id)
        )

    async def lock(self, node_uuid: UUID, *, skip_locked: bool = False) -> NodeSession | None:
        return await self._session.scalar(
            select(NodeSession)
            .where(NodeSession.node_uuid == node_uuid)
            .with_for_update(skip_locked=skip_locked)
            .execution_options(populate_existing=True)
        )

    async def pending_sessions(self) -> list[tuple[UUID, UUID]]:
        queued = exists().where(
            Instruction.session_uuid == NodeSession.uuid, Instruction.status == "queued"
        )
        rows = await self._session.execute(
            select(NodeSession.node_uuid, NodeSession.tenant_uuid).where(
                or_(NodeSession.cancel_pending.is_(True), queued)
            )
        )
        return [(node, tenant) for node, tenant in rows.all()]

    async def next_queued(self, session_uuid: UUID) -> Instruction | None:
        return await self._session.scalar(
            select(Instruction)
            .where(Instruction.session_uuid == session_uuid, Instruction.status == "queued")
            .order_by(Instruction.id)
            .limit(1)
        )

    async def cancel_queued(self, session_uuids: Collection[UUID]) -> None:
        await self._session.execute(
            update(Instruction)
            .where(Instruction.session_uuid.in_(session_uuids), Instruction.status == "queued")
            .values(status="cancelled")
        )

    async def instruction(self, session_uuid: UUID, uuid: UUID) -> Instruction | None:
        return await self._session.scalar(
            select(Instruction).where(
                Instruction.session_uuid == session_uuid, Instruction.uuid == uuid
            )
        )

    async def instructions(self, session_uuid: UUID) -> list[Instruction]:
        return list(
            await self._session.scalars(
                select(Instruction)
                .where(Instruction.session_uuid == session_uuid)
                .order_by(Instruction.id)
            )
        )
