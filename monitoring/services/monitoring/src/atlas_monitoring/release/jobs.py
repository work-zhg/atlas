from __future__ import annotations

import logging

from atlas_jobs import Job, JobContext, NoParams

from ..errors import MonitoringError, Unavailable
from ..i18n import t
from .service import ReleaseService

__all__ = ["ReleaseWatch", "RulesKeeper"]

logger = logging.getLogger(__name__)


class ReleaseWatch(Job):
    type = "monitoring.release"
    description = t("job.watchRelease")

    def __init__(self, releases: ReleaseService) -> None:
        self._releases = releases

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._releases.watch()


class RulesKeeper(Job):
    type = "monitoring.rules"
    description = t("job.syncRules")

    def __init__(self, releases: ReleaseService) -> None:
        self._releases = releases

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        try:
            await self._releases.keep()
        except Unavailable as exc:
            logger.warning("这次没对成：%s", exc.message)
        except MonitoringError as exc:
            logger.error("规则文件没写出去，Prometheus 上还是上一版：%s", exc.message)
