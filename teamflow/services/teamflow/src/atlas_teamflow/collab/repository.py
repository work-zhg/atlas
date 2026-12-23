"""SessionRepository：读写节点会话和发给数字员工的指令。"""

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

    # ───────────────────────────── 会话

    async def of_nodes(self, node_uuids: Collection[UUID]) -> dict[UUID, NodeSession]:
        """{节点: 它的会话}；还没开工过的不在里面。"""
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
        """锁住节点的会话再读。skip_locked：别的副本锁着就当没有（它正在投）。"""
        return await self._session.scalar(
            select(NodeSession)
            .where(NodeSession.node_uuid == node_uuid)
            .with_for_update(skip_locked=skip_locked)
        )

    async def pending_sessions(self) -> list[tuple[UUID, UUID]]:
        """有排着的指令、或要取消 run 的 → [(节点, 租户)]。扫描用，跨租户。"""
        queued = exists().where(
            Instruction.session_uuid == NodeSession.uuid, Instruction.status == "queued"
        )
        rows = await self._session.execute(
            select(NodeSession.node_uuid, NodeSession.tenant_uuid).where(
                or_(NodeSession.cancel_pending.is_(True), queued)
            )
        )
        return [(node, tenant) for node, tenant in rows.all()]

    # ───────────────────────────── 指令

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
