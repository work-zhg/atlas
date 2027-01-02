from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from atlas_servicekit import affected
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Approval

_TOOL_NAME_MAX = 128


def _fit_tool_name(name: str) -> str:
    if len(name) <= _TOOL_NAME_MAX:
        return name
    return name[: _TOOL_NAME_MAX - 1] + "…"


class ApprovalRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_many(self, approval_ids: Iterable[UUID]) -> dict[UUID, Approval]:
        ids = set(approval_ids)
        if not ids:
            return {}
        rows = await self._session.scalars(select(Approval).where(Approval.approval_uuid.in_(ids)))
        return {row.approval_uuid: row for row in rows}

    async def create(
        self,
        *,
        approval_id: UUID,
        run_id: UUID,
        tool_name: str,
        args: dict[str, Any],
        tool_call_id: str | None = None,
        kind: str = "tool",
        source: str | None = None,
        reason: str | None = None,
        execution_modes: list[str] | None = None,
    ) -> Approval:
        row = Approval(
            approval_uuid=approval_id,
            run_uuid=run_id,
            tool_name=_fit_tool_name(tool_name),
            args=args,
            status="pending",
            tool_call_id=tool_call_id,
            kind=kind,
            source=source,
            execution_modes=execution_modes,
        )
        row.grounds = reason
        self._session.add(row)
        await self._session.flush()
        return row

    async def get(self, approval_id: UUID) -> Approval | None:
        stmt = select(Approval).where(Approval.approval_uuid == approval_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_pending(self, run_id: UUID) -> list[Approval]:
        stmt = (
            select(Approval)
            .where(Approval.run_uuid == run_id, Approval.status == "pending")
            .order_by(Approval.created_at)
        )
        return list((await self._session.execute(stmt)).scalars())

    async def list_settled(self, run_id: UUID) -> list[Approval]:
        stmt = (
            select(Approval)
            .where(Approval.run_uuid == run_id, Approval.status != "pending")
            .order_by(Approval.created_at)
        )
        return list((await self._session.execute(stmt)).scalars())

    async def decide(
        self,
        approval_id: UUID,
        *,
        decision: str,
        user_id: UUID,
        outcome: dict[str, Any] | None = None,
    ) -> bool:
        stmt = (
            update(Approval)
            .where(Approval.approval_uuid == approval_id, Approval.status == "pending")
            .values(
                status=decision,
                decided_by_uuid=user_id,
                decided_at=datetime.now(UTC),
                outcome=outcome or None,
            )
        )
        return bool(affected(await self._session.execute(stmt)))

    async def expire(self, approval_id: UUID) -> bool:
        stmt = (
            update(Approval)
            .where(Approval.approval_uuid == approval_id, Approval.status == "pending")
            .values(status="expired", decided_at=datetime.now(UTC))
        )
        return bool(affected(await self._session.execute(stmt)))

    async def expire_many(self, run_id: UUID, approval_ids: Iterable[UUID]) -> int:
        stmt = (
            update(Approval)
            .where(
                Approval.run_uuid == run_id,
                Approval.approval_uuid.in_(list(approval_ids)),
                Approval.status == "pending",
            )
            .values(status="expired", decided_at=datetime.now(UTC))
        )
        return affected(await self._session.execute(stmt))

    async def expire_pending(self, run_id: UUID) -> int:
        stmt = (
            update(Approval)
            .where(Approval.run_uuid == run_id, Approval.status == "pending")
            .values(status="expired", decided_at=datetime.now(UTC))
        )
        return affected(await self._session.execute(stmt))
