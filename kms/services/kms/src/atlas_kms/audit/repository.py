from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_servicekit import affected
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import READS, AuditAction, AuditEvent, Outcome

__all__ = ["AuditRepository"]


class AuditRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def append(self, event: AuditEvent) -> None:
        self._session.add(event)

    async def counts(self, key_uuids: Collection[UUID], since: datetime) -> Sequence[Any]:
        return (
            await self._session.execute(
                select(AuditEvent.key_uuid, AuditEvent.action, AuditEvent.outcome, func.count())
                .where(
                    AuditEvent.key_uuid.in_(key_uuids),
                    AuditEvent.category == "crypto",
                    AuditEvent.created_at >= since,
                )
                .group_by(AuditEvent.key_uuid, AuditEvent.action, AuditEvent.outcome)
            )
        ).all()

    async def last_read(self, key_uuid: UUID) -> Sequence[Any]:
        return (
            await self._session.execute(
                select(AuditEvent.version, func.max(AuditEvent.created_at))
                .where(
                    AuditEvent.key_uuid == key_uuid,
                    AuditEvent.action.in_(READS),
                    AuditEvent.outcome == Outcome.OK.value,
                )
                .group_by(AuditEvent.version)
            )
        ).all()

    async def denied_since(self, key_uuid: UUID, since: Mapping[int, datetime]) -> Sequence[Any]:
        conds = [
            and_(AuditEvent.version == v, AuditEvent.created_at >= t) for v, t in since.items()
        ]
        return (
            await self._session.execute(
                select(AuditEvent.version, func.count())
                .where(
                    AuditEvent.key_uuid == key_uuid,
                    AuditEvent.category == "crypto",
                    AuditEvent.outcome == Outcome.DENIED.value,
                    or_(*conds),
                )
                .group_by(AuditEvent.version)
            )
        ).all()

    async def by_caller(self, key_uuid: UUID, since: datetime) -> Sequence[Any]:
        return (
            await self._session.execute(
                select(
                    AuditEvent.caller_code,
                    AuditEvent.action,
                    AuditEvent.outcome,
                    AuditEvent.reason,
                    func.count(),
                    func.max(AuditEvent.created_at),
                )
                .where(
                    AuditEvent.key_uuid == key_uuid,
                    AuditEvent.category == "crypto",
                    AuditEvent.caller_code.is_not(None),
                    AuditEvent.created_at >= since,
                )
                .group_by(
                    AuditEvent.caller_code,
                    AuditEvent.action,
                    AuditEvent.outcome,
                    AuditEvent.reason,
                )
            )
        ).all()

    async def last_call(self, key_uuid: UUID) -> Sequence[Any]:
        return (
            await self._session.execute(
                select(AuditEvent.caller_code, func.max(AuditEvent.created_at))
                .where(
                    AuditEvent.key_uuid == key_uuid,
                    AuditEvent.category == "crypto",
                    AuditEvent.outcome == Outcome.OK.value,
                    AuditEvent.caller_code.is_not(None),
                )
                .group_by(AuditEvent.caller_code)
            )
        ).all()

    async def creators(self, key_uuids: Collection[UUID]) -> Sequence[Any]:
        return (
            await self._session.execute(
                select(AuditEvent.key_uuid, AuditEvent.actor_name).where(
                    AuditEvent.key_uuid.in_(key_uuids),
                    AuditEvent.action == AuditAction.KEY_CREATE.value,
                    AuditEvent.outcome == Outcome.OK.value,
                )
            )
        ).all()

    async def delete_before(self, at: datetime, batch: int) -> int:
        ids = select(AuditEvent.id).where(AuditEvent.created_at < at).limit(batch)
        res = await self._session.execute(
            delete(AuditEvent)
            .where(AuditEvent.id.in_(ids.scalar_subquery()))
            .execution_options(synchronize_session=False)
        )
        return affected(res)
