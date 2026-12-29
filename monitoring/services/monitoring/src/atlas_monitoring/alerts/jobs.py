from __future__ import annotations

import logging

from atlas_jobs import Job, JobContext, NoParams

from ..errors import Unavailable
from ..i18n import t
from .service import AlertService

__all__ = ["AlertSync"]

logger = logging.getLogger(__name__)


class AlertSync(Job):
    type = "monitoring.alerts"
    description = t("job.syncAlerts")

    def __init__(self, alerts: AlertService) -> None:
        self._alerts = alerts

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        try:
            await self._alerts.reconcile()
        except Unavailable as exc:
            logger.warning("这次没和 Alertmanager 对上：%s", exc.message)
        await self._alerts.settle()
