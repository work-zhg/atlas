from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from atlas_engine.contracts import CallStatus
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from ..db.models import Approval, Run, ToolCallRow
from .run import (
    _SUSPENDED,
    _UNFINISHED,
)
from .run_queue import Candidate


class ContinuationQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def suspended_candidates(self, *, after_id: int, limit: int) -> list[Candidate]:
        child = aliased(Run)
        pending = (
            select(Approval.id)
            .where(Approval.run_uuid == Run.run_uuid, Approval.status == "pending")
            .exists()
        )
        working = (
            select(child.id)
            .where(child.parent_run_uuid == Run.run_uuid, child.status.in_(_UNFINISHED))
            .exists()
        )
        decided = (
            select(ToolCallRow.id)
            .join(
                Approval,
                and_(
                    Approval.run_uuid == ToolCallRow.run_uuid,
                    Approval.tool_call_id == ToolCallRow.call_id,
                ),
            )
            .where(
                ToolCallRow.run_uuid == Run.run_uuid,
                ToolCallRow.status != CallStatus.DONE,
                Approval.status != "pending",
            )
            .exists()
        )
        stmt = (
            select(Run.id, Run.run_uuid, Run.tenant_uuid)
            .where(
                Run.id > after_id,
                Run.status.in_(_SUSPENDED),
                Run.waiting_on.isnot(None),
                or_(and_(~pending, ~working), decided),
            )
            .order_by(Run.id)
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).all()
        return [Candidate(id=i, run_uuid=u, tenant_uuid=t) for i, u, t in rows]

    async def unfinished_children_of(self, run_ids: Sequence[UUID]) -> list[UUID]:
        stmt = select(Run.run_uuid).where(
            Run.parent_run_uuid.in_(run_ids), Run.status.in_(_UNFINISHED)
        )
        return list((await self._session.execute(stmt)).scalars())
