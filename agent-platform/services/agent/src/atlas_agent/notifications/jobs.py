from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams
from atlas_servicekit import Sessions
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import delete, or_, select

from ..db.models import DeliveryStatus, Notification, NotificationDelivery
from ..i18n import t
from ..settings import Settings
from .sending import NotificationSender

__all__ = ["NotificationCleanupJob", "NotificationJob"]

logger = logging.getLogger(__name__)

_BATCH = 20
_LEASE = timedelta(seconds=120)


class NotificationJob(Job):
    type = "agent.notifications"
    description = t("job.notifications")

    def __init__(self, sessions: Sessions, sender: NotificationSender) -> None:
        self._sessions = sessions
        self._sender = sender

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        while claimed := await self._claim():
            waiting: dict[tuple[UUID, UUID], list[UUID]] = defaultdict(list)
            accepted: dict[UUID, list[UUID]] = defaultdict(list)
            for key, status, tenant, uid in claimed:
                if status == "accepted":
                    accepted[tenant].append(key)
                else:
                    waiting[(tenant, uid)].append(key)
            # 逐个：各是不同企业、不同的人，各开各的事务；一批最多 20 个
            await asyncio.gather(
                *(self._send(tenant, keys) for (tenant, _), keys in waiting.items()),
                *(self._ask(tenant, keys) for tenant, keys in accepted.items()),
            )

    async def _claim(self) -> Sequence[tuple[UUID, DeliveryStatus, UUID, UUID]]:
        now, d, n = utcnow(), NotificationDelivery, Notification
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                rows = (
                    await session.execute(
                        select(d, n.user_uuid)
                        .join(n, n.notification_uuid == d.notification_uuid)
                        .where(d.next_at <= now, or_(d.lease_until.is_(None), d.lease_until < now))
                        .order_by(d.next_at, d.id)
                        .limit(_BATCH)
                        .with_for_update(skip_locked=True, of=d)
                    )
                ).all()
                for row, _ in rows:
                    row.lease_until = now + _LEASE
                claimed = [
                    (row.delivery_uuid, row.status, row.tenant_uuid, uid) for row, uid in rows
                ]
                await session.commit()
        return claimed

    async def _send(self, tenant: UUID, keys: Sequence[UUID]) -> None:
        with TenantScope.enter(tenant):
            # 逐个：同一个人的几条按先后发；免打扰攒下的，第一条会把后面的并掉
            for key in keys:
                try:
                    await self._sender.send(key)
                except Exception:
                    logger.exception("通知 %s 没有送出，稍后再试", key)
                    await self._sender.failed(key)

    async def _ask(self, tenant: UUID, keys: Sequence[UUID]) -> None:
        with TenantScope.enter(tenant):
            try:
                await self._sender.ask(keys)
            except Exception:
                logger.exception("企业 %s 的通知没问到送达", tenant)


class NotificationCleanupJob(Job):
    type = "agent.notification_cleanup"
    description = t("job.notificationCleanup")

    def __init__(self, sessions: Sessions, settings: Settings) -> None:
        self._sessions = sessions
        self._settings = settings

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        old = utcnow() - timedelta(days=self._settings.schedule_keep_days)
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                await session.execute(
                    delete(NotificationDelivery).where(NotificationDelivery.created_at < old)
                )
                await session.execute(delete(Notification).where(Notification.created_at < old))
                await session.commit()
