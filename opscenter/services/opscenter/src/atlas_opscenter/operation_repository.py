"""OperationRepository：读写租户操作的两张表（ops_tenant_operation、ops_operation_step）。

★ 一个操作同时只由一个实例推进：靠租约（lease_owner / lease_until），领、续、放都是一条带条件的
  UPDATE，改到一行才算数。
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_servicekit import affected
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .db.models import Initiator, OperationStep, StepStatus, TenantOperation

__all__ = ["OperationRepository"]


class OperationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, ops: Iterable[tuple[TenantOperation, Sequence[OperationStep]]]) -> None:
        """操作连同它的步骤。"""
        pairs = list(ops)
        self._session.add_all(op for op, _ in pairs)
        self._session.add_all(step for _, steps in pairs for step in steps)

    # ───────────────────────────── 查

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
        """从新到旧。"""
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
        """进行中的操作（一个租户同时最多一个），从旧到新；tenant_uuids：None = 不限租户。"""
        stmt = select(TenantOperation).where(TenantOperation.status == "RUNNING")
        if tenant_uuids is not None:
            stmt = stmt.where(TenantOperation.tenant_uuid.in_(tenant_uuids))
        stmt = stmt.order_by(TenantOperation.created_at, TenantOperation.id).limit(limit)
        return list(await self._session.scalars(stmt))

    async def busy(self, tenant_uuids: Collection[UUID]) -> set[UUID]:
        """这些租户里，有进行中操作的。"""
        return set(
            await self._session.scalars(
                select(TenantOperation.tenant_uuid).where(
                    TenantOperation.tenant_uuid.in_(tenant_uuids),
                    TenantOperation.status == "RUNNING",
                )
            )
        )

    async def openers(self, tenant_uuids: Collection[UUID]) -> dict[UUID, Initiator]:
        """{租户: 开通它的那次操作的发起人}；作废的不算。"""
        rows = await self._session.execute(
            select(TenantOperation.tenant_uuid, TenantOperation.initiator).where(
                TenantOperation.kind == "OPEN",
                TenantOperation.status != "VOID",
                TenantOperation.tenant_uuid.in_(tenant_uuids),
            )
        )
        return {tenant: Initiator(initiator) for tenant, initiator in rows.all()}

    # ───────────────────────────── 步骤

    async def steps_of(
        self, operation_uuids: Collection[UUID], *, seq: int | None = None
    ) -> dict[UUID, list[OperationStep]]:
        """{操作: 它的步骤，按先后}；seq：只要第几步。"""
        out: dict[UUID, list[OperationStep]] = {u: [] for u in operation_uuids}
        if out:
            stmt = select(OperationStep).where(OperationStep.operation_uuid.in_(out))
            if seq is not None:
                stmt = stmt.where(OperationStep.seq == seq)
            for step in await self._session.scalars(stmt.order_by(OperationStep.seq)):
                out[step.operation_uuid].append(step)
        return out

    async def stuck(self, operation_uuids: Collection[UUID]) -> set[UUID]:
        """有一步失败了、等着重试的操作。"""
        return set(
            await self._session.scalars(
                select(OperationStep.operation_uuid).where(
                    OperationStep.operation_uuid.in_(operation_uuids),
                    OperationStep.status == StepStatus.FAILED,
                )
            )
        )

    # ───────────────────────────── 后台推进：找到期的、租约

    async def due(self, now: datetime, limit: int) -> list[UUID]:
        """没人在推进、有步骤到期的；再加上步骤都做完了却还没收尾的（收尾那一刻进程退出了）。
        两种各最多 limit 个。"""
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
        """领一个操作来推进；别的实例领着就 False。"""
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
        """★ 只改还在自己手里的：租约过期后可能已经被别的实例领走。"""
        changed = await self._session.execute(
            update(TenantOperation)
            .where(
                TenantOperation.operation_uuid == operation_uuid,
                TenantOperation.lease_owner == owner,
            )
            .values(**values)
        )
        return affected(changed) == 1
