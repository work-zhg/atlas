from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from datetime import datetime
from typing import Any, NamedTuple
from uuid import UUID

from atlas_servicekit import affected
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .db.models import Initiator, OperationStep, StepStatus, TenantOperation

__all__ = ["OperationRepository", "Progress"]


class Progress(NamedTuple):
    done: int
    total: int
    stuck: bool


class OperationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, ops: Iterable[tuple[TenantOperation, Sequence[OperationStep]]]) -> None:
        pairs = list(ops)
        self._session.add_all(op for op, _ in pairs)
        self._session.add_all(step for _, steps in pairs for step in steps)

    async def get(self, operation_uuid: UUID) -> TenantOperation | None:
        return (await self.many([operation_uuid])).get(operation_uuid)

    async def many(self, operation_uuids: Collection[UUID]) -> dict[UUID, TenantOperation]:
        rows = await self._session.scalars(
            select(TenantOperation).where(TenantOperation.operation_uuid.in_(operation_uuids))
        )
        return {op.operation_uuid: op for op in rows}

    async def of_tenant(
        self, tenant_uuid: UUID, *, limit: int | None = None
    ) -> list[TenantOperation]:
        return list(
            await self._session.scalars(
                select(TenantOperation)
                .where(TenantOperation.tenant_uuid == tenant_uuid)
                .order_by(TenantOperation.created_at.desc())
                .limit(limit)
            )
        )

    async def running(
        self, tenant_uuids: Collection[UUID] | None, *, limit: int
    ) -> list[TenantOperation]:
        stmt = select(TenantOperation).where(TenantOperation.status == "RUNNING")
        if tenant_uuids is not None:
            stmt = stmt.where(TenantOperation.tenant_uuid.in_(tenant_uuids))
        stmt = stmt.order_by(TenantOperation.created_at, TenantOperation.id).limit(limit)
        return list(await self._session.scalars(stmt))

    async def busy(self, tenant_uuids: Collection[UUID]) -> set[UUID]:
        return set(
            await self._session.scalars(
                select(TenantOperation.tenant_uuid).where(
                    TenantOperation.tenant_uuid.in_(tenant_uuids),
                    TenantOperation.status == "RUNNING",
                )
            )
        )

    async def openers(self, tenant_uuids: Collection[UUID]) -> dict[UUID, Initiator]:
        rows = await self._session.execute(
            select(TenantOperation.tenant_uuid, TenantOperation.initiator).where(
                TenantOperation.kind == "OPEN",
                TenantOperation.status != "VOID",
                TenantOperation.tenant_uuid.in_(tenant_uuids),
            )
        )
        return {tenant: Initiator(initiator) for tenant, initiator in rows.all()}

    async def steps_of(
        self, operation_uuids: Collection[UUID], *, seq: int | None = None
    ) -> dict[UUID, list[OperationStep]]:
        out: dict[UUID, list[OperationStep]] = {u: [] for u in operation_uuids}
        if out:
            stmt = select(OperationStep).where(OperationStep.operation_uuid.in_(out))
            if seq is not None:
                stmt = stmt.where(OperationStep.seq == seq)
            for step in await self._session.scalars(stmt.order_by(OperationStep.seq)):
                out[step.operation_uuid].append(step)
        return out

    async def progress(self, operation_uuids: Collection[UUID]) -> dict[UUID, Progress]:
        rows = await self._session.execute(
            select(
                OperationStep.operation_uuid,
                func.count().filter(OperationStep.status == StepStatus.DONE),
                func.count(),
                func.count().filter(OperationStep.status == StepStatus.FAILED),
            )
            .where(OperationStep.operation_uuid.in_(operation_uuids))
            .group_by(OperationStep.operation_uuid)
        )
        return {uuid: Progress(done, total, failed > 0) for uuid, done, total, failed in rows}

    async def due(self, now: datetime, limit: int) -> list[UUID]:
        free = or_(TenantOperation.lease_until.is_(None), TenantOperation.lease_until < now)
        due = await self._session.scalars(
            select(TenantOperation.operation_uuid)
            .join(OperationStep, OperationStep.operation_uuid == TenantOperation.operation_uuid)
            .where(
                TenantOperation.status == "RUNNING",
                OperationStep.status != StepStatus.DONE,
                OperationStep.next_attempt_at <= now,
                free,
            )
            .distinct()
            .limit(limit)
        )
        undone = select(OperationStep.id).where(
            OperationStep.operation_uuid == TenantOperation.operation_uuid,
            OperationStep.status != StepStatus.DONE,
        )
        unfinished = await self._session.scalars(
            select(TenantOperation.operation_uuid)
            .where(TenantOperation.status == "RUNNING", free, ~undone.exists())
            .limit(limit)
        )
        return [*due, *unfinished]

    async def claim(
        self, operation_uuid: UUID, owner: str, *, now: datetime, until: datetime
    ) -> bool:
        changed = await self._session.execute(
            update(TenantOperation)
            .where(
                TenantOperation.operation_uuid == operation_uuid,
                TenantOperation.status == "RUNNING",
                or_(TenantOperation.lease_until.is_(None), TenantOperation.lease_until < now),
            )
            .values(lease_owner=owner, lease_until=until)
        )
        return affected(changed) == 1

    async def update_mine(self, operation_uuid: UUID, owner: str, **values: Any) -> bool:
        changed = await self._session.execute(
            update(TenantOperation)
            .where(
                TenantOperation.operation_uuid == operation_uuid,
                TenantOperation.lease_owner == owner,
            )
            .values(**values)
        )
        return affected(changed) == 1
