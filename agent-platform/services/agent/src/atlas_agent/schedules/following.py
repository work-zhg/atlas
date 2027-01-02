from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from atlas_base import utcnow
from atlas_servicekit import Sessions
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import and_, exists, or_, select
from sqlalchemy.orm import aliased

from ..db.models import Approval, FireStatus, Notification, Run, ScheduledTask, TaskFire
from ..db.session import fetch_one
from ..repositories.ledger import LedgerRepository
from .notices import TaskNotices
from .repository import waits_of

__all__ = ["FireFollower"]

_BATCH = 200
_ENDED: dict[str, FireStatus] = {
    "succeeded": "done",
    "failed": "failed",
    "interrupted": "failed",
    "cancelled": "cancelled",
}


class FireFollower:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def changed(self) -> Sequence[tuple[UUID, UUID]]:
        f, n, asked = TaskFire, Notification, aliased(Approval)
        waits = exists(waits_of(f.run_uuid).order_by(None).correlate(f).subquery())
        answered = exists().where(
            n.source_uuid == f.fire_uuid,
            n.kind == "waiting",
            n.settled_at.is_(None),
            ~exists().where(asked.approval_uuid == n.subject_uuid, asked.status == "pending"),
        )
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                rows = await session.execute(
                    select(f.fire_uuid, f.tenant_uuid)
                    .outerjoin(Run, Run.run_uuid == f.run_uuid)
                    .where(
                        f.status.in_(("running", "waiting")),
                        or_(
                            Run.id.is_(None),
                            Run.status.in_(list(_ENDED)),
                            and_(f.status == "running", waits),
                            and_(f.status == "waiting", or_(~waits, answered)),
                        ),
                    )
                    .order_by(f.id)
                    .limit(_BATCH)
                )
                return [(fire, tenant) for fire, tenant in rows]

    async def follow(self, fire_uuid: UUID) -> None:
        async with self._sessions() as session:
            fire = await session.scalar(
                select(TaskFire)
                .where(
                    TaskFire.fire_uuid == fire_uuid,
                    TaskFire.status.in_(("running", "waiting")),
                )
                .with_for_update(skip_locked=True)
            )
            if fire is None:
                return
            run = await fetch_one(session, Run, Run.run_uuid == fire.run_uuid)
            task = (
                await fetch_one(session, ScheduledTask, ScheduledTask.task_uuid == fire.task_uuid)
                if fire.task_uuid is not None
                else None
            )
            notices = TaskNotices(session)
            ended = _ENDED.get(run.status) if run is not None else "cancelled"
            if ended is not None:
                fire.settle(ended, "run_failed" if ended == "failed" else None, utcnow())
                if task is not None:
                    said = ""
                    if ended == "done" and run is not None:
                        words = await LedgerRepository(session).last_words([run.run_uuid])
                        said = words.get(run.run_uuid, "")
                    await notices.ended(fire, task, run, said)
            else:
                pending = (await session.scalars(waits_of(fire.run_uuid))).all()
                if pending:
                    fire.waiting()
                    if task is not None:
                        await notices.waiting(fire, task, pending)
                else:
                    fire.resumed()
                    await notices.resumed(fire)
            await session.commit()
