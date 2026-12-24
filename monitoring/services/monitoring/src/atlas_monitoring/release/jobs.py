"""定时：等发布生效、隔一阵对一遍规则文件。"""

from __future__ import annotations

import logging

from atlas_jobs import Job, JobContext, NoParams

from ..errors import Unavailable
from .service import ReleaseService

__all__ = ["ReleaseWatch", "RulesKeeper"]

logger = logging.getLogger(__name__)


class ReleaseWatch(Job):
    type = "monitoring.release"
    description = "问 Prometheus 换上新规则没有；太久没换上就放回上一版"

    def __init__(self, releases: ReleaseService) -> None:
        self._releases = releases

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._releases.watch()


class RulesKeeper(Job):
    type = "monitoring.rules"
    description = "对一遍 Prometheus 上的业务规则，不是现在这一版就重写"

    def __init__(self, releases: ReleaseService) -> None:
        self._releases = releases

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        try:
            await self._releases.keep()
        except Unavailable as exc:
            logger.warning("这次没对成：%s", exc.message)
