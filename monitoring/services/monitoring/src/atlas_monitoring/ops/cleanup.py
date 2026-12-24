"""CleanupJob：删掉太久以前的历史。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams
from sqlalchemy import delete, select

from ..alerts import Alert
from ..db.session import Sessions
from ..notify import Delivery, Outgoing
from ..release import Release

__all__ = ["CleanupJob"]

#: 一轮最多删几条告警
BATCH = 2000


class CleanupJob(Job):
    type = "monitoring.cleanup"
    description = "删掉太久以前的告警历史、通知记录、发布记录"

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
        async with self._sessions() as s, s.begin():
            old = [
                *await s.scalars(
                    select(Alert.alert_uuid).where(Alert.ended_at < before).limit(BATCH)
                )
            ]
            await s.execute(delete(Delivery).where(Delivery.alert_uuid.in_(old)))
            await s.execute(delete(Alert).where(Alert.alert_uuid.in_(old)))
            await s.execute(delete(Outgoing).where(Outgoing.created_at < before))
            await s.execute(
                delete(Release).where(Release.created_at < before, Release.lock.is_(None))
            )
