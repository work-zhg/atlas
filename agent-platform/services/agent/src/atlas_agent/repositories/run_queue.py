from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from atlas_servicekit import affected
from sqlalchemy import ColumnElement, and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Run
from .run import _LEASED, _SUSPENDED


class TakeoverReason(StrEnum):
    HANDOFF = "handoff"
    EXPIRED = "expired"


@dataclass(frozen=True)
class Taken:
    takeover: TakeoverReason | None


@dataclass(frozen=True)
class Candidate:
    id: int
    run_uuid: UUID
    tenant_uuid: UUID


def _orphaned(now: datetime) -> ColumnElement[bool]:
    return and_(Run.status.in_(_LEASED), Run.lease_until.isnot(None), Run.lease_until < now)


class RunQueue:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def take(self, run_id: UUID, *, owner: str, lease_s: float) -> Taken | None:
        now = utcnow()
        stmt = (
            select(Run.status, Run.owner)
            .where(Run.run_uuid == run_id, or_(Run.status == "queued", _orphaned(now)))
            .with_for_update(skip_locked=True)
        )
        row = (await self._session.execute(stmt)).one_or_none()
        if row is None:
            return None
        status, previous = row
        takeover = None
        if status != "queued":
            takeover = TakeoverReason.HANDOFF if previous is None else TakeoverReason.EXPIRED
        values: dict[str, Any] = {
            "status": "running",
            "owner": owner,
            "lease_until": now + timedelta(seconds=lease_s),
            "queued_at": None,
            "claimed_at": now,
            "started_at": func.coalesce(Run.started_at, now),
        }
        if takeover is not None:
            values["takeovers"] = Run.takeovers + 1
        if takeover is TakeoverReason.EXPIRED:
            values["stalled_takeovers"] = Run.stalled_takeovers + 1
        await self._session.execute(update(Run).where(Run.run_uuid == run_id).values(**values))
        return Taken(takeover=takeover)

    async def renew(self, run_ids: list[UUID], *, owner: str, lease_s: float) -> set[UUID]:
        if not run_ids:
            return set()
        held = (Run.run_uuid.in_(run_ids), Run.owner == owner, Run.status.in_(_LEASED))
        await self._session.execute(
            update(Run).where(*held).values(lease_until=utcnow() + timedelta(seconds=lease_s))
        )
        return set((await self._session.execute(select(Run.run_uuid).where(*held))).scalars())

    async def release(self, run_id: UUID, *, owner: str) -> bool:
        result = await self._session.execute(
            update(Run)
            .where(Run.run_uuid == run_id, Run.owner == owner, Run.status.in_(_LEASED))
            .values(owner=None, lease_until=utcnow())
        )
        return bool(affected(result))

    async def requeue(self, run_id: UUID) -> bool:
        result = await self._session.execute(
            update(Run)
            .where(Run.run_uuid == run_id, Run.status.in_(_SUSPENDED))
            .values(status="queued", queued_at=utcnow())
        )
        return bool(affected(result))

    async def candidates(
        self, *, after_id: int, limit: int, queued_for_s: float
    ) -> list[Candidate]:
        now = utcnow()
        waited = or_(Run.queued_at.is_(None), Run.queued_at < now - timedelta(seconds=queued_for_s))
        stmt = (
            select(Run.id, Run.run_uuid, Run.tenant_uuid)
            .where(
                Run.id > after_id,
                or_(and_(Run.status == "queued", waited), _orphaned(now)),
            )
            .order_by(Run.id)
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).all()
        return [Candidate(id=i, run_uuid=u, tenant_uuid=t) for i, u, t in rows]
