from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from atlas_base import utcnow
from atlas_servicekit import Sessions
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import FireReason, Run, ScheduledTask, TaskFire
from ..db.session import fetch_one
from ..errors import AppError
from ..services.thread import TaskOrigin
from .checking import StartCheck, StartVerdict
from .conversation import Errand, TaskConversations
from .notices import TaskNotices

__all__ = ["FireStarter"]

logger = logging.getLogger(__name__)

_BATCH = 20
_LEASE = timedelta(seconds=120)
_GIVE_UP = timedelta(hours=1)
_FIRST_RETRY_S, _MAX_RETRY_S = 15, 300


class FireStarter:
    def __init__(self, sessions: Sessions, conversations: TaskConversations) -> None:
        self._sessions = sessions
        self._conversations = conversations

    async def claim(self) -> Sequence[tuple[UUID, UUID]]:
        now, f = utcnow(), TaskFire
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                rows = (
                    await session.scalars(
                        select(f)
                        .where(f.next_at <= now, or_(f.lease_until.is_(None), f.lease_until < now))
                        .order_by(f.next_at, f.id)
                        .limit(_BATCH)
                        .with_for_update(skip_locked=True)
                    )
                ).all()
                for row in rows:
                    row.lease_until = now + _LEASE
                claimed = [(row.fire_uuid, row.tenant_uuid) for row in rows]
                await session.commit()
        return claimed

    async def start(self, fire_uuid: UUID) -> None:
        try:
            await self._start(fire_uuid)
        except AppError as exc:
            if exc.status_code >= 500:
                raise
            logger.info("定时任务这一次 %s 没能开始：%s", fire_uuid, exc.code)
            await self._refuse(fire_uuid, "bad_settings")

    async def _start(self, fire_uuid: UUID) -> None:
        async with self._sessions() as session:
            fire = await self._pending(session, fire_uuid)
            if fire is None:
                return
            run = await self._already(session, fire)
            if run is None:
                task = await self._task_of(session, fire)
                if task is None:
                    fire.settle("cancelled", None, utcnow())
                else:
                    run = await self._run(session, fire, task)
            if run is not None:
                fire.opened(run)
            await session.commit()

    async def _run(self, session: AsyncSession, fire: TaskFire, task: ScheduledTask) -> UUID | None:
        c = self._conversations
        verdict = await StartCheck(session, c.settings, c.uc).check(task)
        if verdict.principal is None or verdict.plan is None:
            await self._decline(session, fire, task, verdict)
            return None
        due = fire.due_at.astimezone(ZoneInfo(task.timezone))
        errand = Errand(
            plan=verdict.plan,
            title=f"{task.name} · {due:%m-%d %H:%M}",
            workspace_dir=task.workspace_dir,
            instructions=task.instructions,
            origin=TaskOrigin(task.task_uuid),
        )
        if fire.thread_uuid is None:
            fire.thread_uuid = await c.open(session, verdict.principal, errand)
            await session.commit()
        return await c.send(session, verdict.principal, fire.thread_uuid, errand)

    @staticmethod
    async def _decline(
        session: AsyncSession, fire: TaskFire, task: ScheduledTask, verdict: StartVerdict
    ) -> None:
        notices, now = TaskNotices(session), utcnow()
        match verdict.answer, verdict.reason:
            case "stop", ("agent_gone" | "device_gone") as reason:
                task.pause(reason)
                fire.settle("not_started", reason, now)
                await notices.paused(fire, task)
            case "skip", reason:
                fire.settle("skipped", reason, now)
            case _, reason:
                fire.settle("not_started", reason, now)
                await notices.not_started(fire, task)

    async def _refuse(self, fire_uuid: UUID, reason: FireReason) -> None:
        async with self._sessions() as session:
            fire = await self._pending(session, fire_uuid)
            if fire is None:
                return
            fire.settle("not_started", reason, utcnow())
            task = await self._task_of(session, fire)
            if task is not None:
                await TaskNotices(session).not_started(fire, task)
            await session.commit()

    async def failed(self, fire_uuid: UUID) -> None:
        now = utcnow()
        async with self._sessions() as session:
            fire = await self._pending(session, fire_uuid)
            if fire is None:
                return
            if now - fire.created_at <= _GIVE_UP:
                wait = min(_FIRST_RETRY_S * 2 ** min(fire.attempts, 10), _MAX_RETRY_S)
                fire.attempts += 1
                fire.next_at, fire.lease_until = now + timedelta(seconds=wait), None
                await session.commit()
                return
        await self._refuse(fire_uuid, "system_busy")

    @staticmethod
    async def _pending(session: AsyncSession, fire_uuid: UUID) -> TaskFire | None:
        return await fetch_one(
            session, TaskFire, TaskFire.fire_uuid == fire_uuid, TaskFire.status == "pending"
        )

    @staticmethod
    async def _task_of(session: AsyncSession, fire: TaskFire) -> ScheduledTask | None:
        if fire.task_uuid is None:
            return None
        return await fetch_one(session, ScheduledTask, ScheduledTask.task_uuid == fire.task_uuid)

    @staticmethod
    async def _already(session: AsyncSession, fire: TaskFire) -> UUID | None:
        if fire.thread_uuid is None:
            return None
        return await session.scalar(
            select(Run.run_uuid)
            .where(Run.thread_uuid == fire.thread_uuid)
            .order_by(Run.id)
            .limit(1)
        )
