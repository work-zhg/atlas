from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from uuid import UUID

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams
from atlas_servicekit import Sessions
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import and_, delete, or_, select

from ..db.models import Reminder
from ..i18n import t
from .delivery import ReminderDelivery
from .finding import ReminderFinder

__all__ = ["ReminderCleanupJob", "RemindersJob"]

logger = logging.getLogger(__name__)

_BATCH = 20
_LEASE = timedelta(seconds=120)
_KEEP = timedelta(days=7)


class RemindersJob(Job):
    type = "agent.reminders"
    description = t("job.reminders")

    def __init__(
        self, sessions: Sessions, finder: ReminderFinder, delivery: ReminderDelivery
    ) -> None:
        self._sessions = sessions
        self._finder = finder
        self._delivery = delivery

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._finder.find()
        while claimed := await self._claim():
            # 逐个：各是不同企业、不同的人，各开各的事务；一批最多 20 个
            await asyncio.gather(*(self._one(key, tenant) for key, tenant in claimed))

    async def _claim(self) -> list[tuple[UUID, UUID]]:
        now = utcnow()
        r = Reminder
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                rows = list(
                    await session.scalars(
                        select(r)
                        .where(
                            or_(
                                and_(r.next_at <= now, r.lease_until.is_(None)),
                                r.lease_until < now,
                            )
                        )
                        .order_by(r.id)
                        .limit(_BATCH)
                        .with_for_update(skip_locked=True)
                    )
                )
                for row in rows:
                    row.lease_until = now + _LEASE
                claimed = [(row.reminder_uuid, row.tenant_uuid) for row in rows]
                await session.commit()
        return claimed

    async def _one(self, key: UUID, tenant: UUID) -> None:
        with TenantScope.enter(tenant):
            try:
                await self._delivery.deliver(key)
            except Exception:
                logger.exception("提醒 %s 没有送出，稍后再试", key)
                await self._delivery.failed(key)


class ReminderCleanupJob(Job):
    type = "agent.reminder_cleanup"
    description = t("job.reminderCleanup")

    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                await session.execute(
                    delete(Reminder).where(Reminder.created_at < utcnow() - _KEEP)
                )
                await session.commit()
