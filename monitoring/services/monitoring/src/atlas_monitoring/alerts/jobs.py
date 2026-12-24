"""AlertSync：定时和 Alertmanager 对一遍，核对说恢复了的。"""

from __future__ import annotations

import logging

from atlas_jobs import Job, JobContext, NoParams

from ..errors import Unavailable
from .service import AlertService

__all__ = ["AlertSync"]

logger = logging.getLogger(__name__)


class AlertSync(Job):
    type = "monitoring.alerts"
    description = "和 Alertmanager 对一遍正在触发的；说恢复了的，看到数回到上限以下才算完"

    def __init__(self, alerts: AlertService) -> None:
        self._alerts = alerts

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        try:
            await self._alerts.reconcile()
        except Unavailable as exc:
            # 问不到就先不对：已经收到的照样核对
            logger.warning("这次没和 Alertmanager 对上：%s", exc.message)
        await self._alerts.settle()
