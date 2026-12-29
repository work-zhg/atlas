from __future__ import annotations

import logging
from collections import defaultdict
from uuid import UUID

from atlas_jobs import Job, JobContext, NoParams
from atlas_servicekit import Sessions
from atlas_tenancy import SystemReason, TenantScope, TenantSweep

from ..i18n import t
from ..projects import ProjectRepository
from ..repo import RepoHost
from .repository import IndexRepository
from .updater import IndexUpdater

__all__ = ["PollHeadsJob", "UpdateIndexJob"]

logger = logging.getLogger(__name__)

BATCH = 10
PAGE = 500


class UpdateIndexJob(Job):
    type = "wiki.update_index"
    description = t("job.updateSearch")

    def __init__(self, sessions: Sessions, updater: IndexUpdater) -> None:
        self._sessions = sessions
        self._updater = updater

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        async def fetch() -> list[tuple[UUID, UUID]]:
            async with self._sessions() as session:
                return await IndexRepository(session).behind(BATCH)

        await TenantSweep.each(fetch, self._updater.run)


class PollHeadsJob(Job):
    type = "wiki.poll_heads"
    description = t("job.checkCommits")

    def __init__(self, sessions: Sessions, host: RepoHost) -> None:
        self._sessions = sessions
        self._host = host

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        after = 0
        # 逐个：一页一页取项目，每页按企业合成一次问
        while True:
            with TenantScope.system(SystemReason.SWEEP):
                async with self._sessions() as session:
                    rows = await ProjectRepository(session).watched(after, PAGE)
            if not rows:
                return
            after = rows[-1][0]
            by_tenant: dict[UUID, list[UUID]] = defaultdict(list)
            for _, project, tenant in rows:
                by_tenant[tenant].append(project)

            async def tenants(
                found: dict[UUID, list[UUID]] = by_tenant,
            ) -> list[tuple[list[UUID], UUID]]:
                return [(projects, tenant) for tenant, projects in found.items()]

            await TenantSweep.each(tenants, self._compare)

    async def _compare(self, projects: list[UUID]) -> None:
        heads = await self._host.heads(projects)
        async with self._sessions() as session:
            index = IndexRepository(session)
            known = await index.wanted(projects)
            moved = {p: h.commit for p, h in heads.items() if h.commit and h.commit != known.get(p)}
            await index.want_many(moved)
            await session.commit()
