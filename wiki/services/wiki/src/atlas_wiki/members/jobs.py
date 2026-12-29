from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import timedelta
from uuid import UUID

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams
from atlas_servicekit import Sessions
from atlas_tenancy import SystemReason, TenantScope, TenantSweep

from ..access import UserCenterGateway
from ..i18n import t
from .model import RoleSync
from .repository import SyncRepository
from .sync import RoleSyncer

__all__ = ["CheckGitJob", "PollRostersJob", "RetryFailedJob"]

logger = logging.getLogger(__name__)

POLL_EVERY = timedelta(minutes=5)
CHECK_EVERY = timedelta(hours=1)
BATCH = 100

type Claimed = list[tuple[UUID, UUID]]
type ProjectCheck = Callable[[UUID], Awaitable[None]]


async def _claimed(
    sessions: Sessions, pick: Callable[[SyncRepository], Awaitable[Claimed]]
) -> Claimed:
    async with sessions() as session:
        rows = await pick(SyncRepository(session))
        await session.commit()
    return rows


class RetryFailedJob(Job):
    type = "wiki.retry_members"
    description = t("job.retryMembers")

    def __init__(self, sessions: Sessions, syncer: RoleSyncer) -> None:
        self._sessions = sessions
        self._syncer = syncer

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        async def fetch() -> Claimed:
            return await _claimed(self._sessions, lambda rows: rows.due(utcnow(), BATCH))

        await TenantSweep.each(fetch, self._syncer.run)


class PollRostersJob(Job):
    type = "wiki.poll_rosters"
    description = t("job.refreshMembers")

    def __init__(self, sessions: Sessions, uc: UserCenterGateway, syncer: RoleSyncer) -> None:
        self._sessions = sessions
        self._uc = uc
        self._syncer = syncer

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        with TenantScope.system(SystemReason.SWEEP):
            claimed = await _claimed(
                self._sessions,
                lambda rows: rows.claim(RoleSync.compared_at, utcnow() - POLL_EVERY, BATCH),
            )
        by_tenant: dict[UUID, list[UUID]] = defaultdict(list)
        for project, tenant in claimed:
            by_tenant[tenant].append(project)

        async def tenants() -> list[tuple[list[UUID], UUID]]:
            return [(projects, tenant) for tenant, projects in by_tenant.items()]

        await TenantSweep.each(tenants, self._compare)

    async def _compare(self, projects: list[UUID]) -> None:
        rosters = await self._uc.rosters(projects)
        # 逐个：每个项目各自加锁、各自记进度，一个没成不影响别的
        for project, roster in rosters.items():
            try:
                await self._syncer.run(project, roster)
            except Exception:
                logger.exception("同步项目 %s 的成员没成，下一轮再来", project)


class CheckGitJob(Job):
    type = "wiki.check_git"
    description = t("job.checkMembers")

    def __init__(self, sessions: Sessions, *checks: ProjectCheck) -> None:
        self._sessions = sessions
        self._checks = checks

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        async def fetch() -> Claimed:
            return await _claimed(
                self._sessions,
                lambda rows: rows.claim(RoleSync.checked_at, utcnow() - CHECK_EVERY, BATCH),
            )

        await TenantSweep.each(fetch, self._check)

    async def _check(self, project: UUID) -> None:
        # 逐个：角色和推送规则各查各的，固定两样
        for check in self._checks:
            await check(project)
