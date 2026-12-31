from __future__ import annotations

import logging

from atlas_jobs import Job, JobContext, NoParams
from atlas_servicekit import Sessions, transaction
from atlas_tenancy import TenantScope
from atlas_ucclient import PlatformCompany

from ..i18n import t
from .host_container import HOST_CONTAINER
from .installer import PresetInstaller

__all__ = ["PresetJob"]

logger = logging.getLogger(__name__)


class PresetJob(Job):
    type = "report.presets"
    description = t("job.presets")

    def __init__(self, sessions: Sessions, company: PlatformCompany) -> None:
        self._sessions = sessions
        self._company = company
        self._done = False

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        if self._done:
            return
        tenant = await self._company.find()
        if tenant is None:
            logger.info("平台企业还没有开通报表平台，内置看板开通以后再装")
            return
        with TenantScope.enter(tenant):
            async with transaction(self._sessions) as session:
                changed = await PresetInstaller(session, tenant).install((HOST_CONTAINER,))
        self._done = True
        logger.info("内置看板装好了，变更：%s", "、".join(changed) or "无")
