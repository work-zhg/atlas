from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams
from atlas_servicekit import Sessions
from atlas_tenancy import TenantSweep

from ..content import ContentKeys, ContentStore
from ..i18n import t
from ..projects import ProjectRepository

__all__ = ["CleanStagedJob"]

KEEP = timedelta(days=1)


class CleanStagedJob(Job):
    type = "wiki.clean_staged"
    description = t("job.dropUnfinishedUploads")

    def __init__(self, sessions: Sessions, store: ContentStore) -> None:
        self._sessions = sessions
        self._store = store

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        async def tenants() -> list[tuple[UUID, UUID]]:
            async with self._sessions() as session:
                return [(t, t) for t in await ProjectRepository(session).tenants()]

        async def clean(tenant: UUID) -> None:
            await self._store.purge(ContentKeys.staged_of(tenant), 1000, before=utcnow() - KEEP)

        await TenantSweep.each(tenants, clean)
