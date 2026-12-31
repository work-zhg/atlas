from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import delete, select

from ..alerts import Alert, Notice
from ..db.session import Sessions
from ..i18n import t
from ..notify import Message
from ..release import Release

__all__ = ["CleanupJob"]

BATCH = 2000


class CleanupJob(Job):
    type = "monitoring.cleanup"
    description = t("job.cleanup")

    def __init__(
        self,
        sessions: Sessions,
        keep_days: Callable[[], int],
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._sessions = sessions
        self._keep_days = keep_days
        self._clock = clock

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        before = self._clock() - timedelta(days=self._keep_days())
        with TenantScope.system(SystemReason.SWEEP):
            await self._clean(before)

    async def _clean(self, before: datetime) -> None:
        async with self._sessions() as s, s.begin():
            old = [
                *await s.scalars(
                    select(Alert.alert_uuid).where(Alert.ended_at < before).limit(BATCH)
                )
            ]
            await s.execute(delete(Notice).where(Notice.alert_uuid.in_(old)))
            await s.execute(delete(Alert).where(Alert.alert_uuid.in_(old)))
            await s.execute(delete(Message).where(Message.created_at < before))
            await s.execute(
                delete(Release).where(Release.created_at < before, Release.lock.is_(None))
            )
