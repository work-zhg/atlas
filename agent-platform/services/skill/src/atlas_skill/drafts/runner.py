from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from datetime import timedelta
from uuid import UUID

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams
from atlas_servicekit import Sessions, affected, transaction
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import ColumnElement, or_, select, update

from ..check.items import Subject
from ..check.results import CheckResult, CheckResults, ModelState
from ..check.service import Material, SafetyCheck
from ..check.targets import Target
from ..db.models import SkillVersion
from ..i18n import t
from ..store.objects import SkillStorage
from ..store.store import SkillStore
from ..versions.status import CheckState
from .reports import targets_of

__all__ = ["CheckRunner", "DraftCheckJob"]

logger = logging.getLogger(__name__)

LEASE = timedelta(minutes=10)
SWEEP_EVERY_S = 60.0
_SWEEP_MAX = 20
_DRAFTS_AT_ONCE = 4
_FILES_AT_ONCE = 5


class CheckRunner:
    def __init__(
        self, sessions: Sessions, storage: Callable[[], SkillStorage], check: SafetyCheck
    ) -> None:
        self._sessions = sessions
        self._storage = storage
        self._check = check
        self._slots = asyncio.Semaphore(_DRAFTS_AT_ONCE)
        self._running: dict[UUID, asyncio.Task[None]] = {}

    def kick(self, tenant: UUID, draft: UUID) -> None:
        before = self._running.get(draft)
        task = asyncio.create_task(self._guarded(tenant, draft, before))
        self._running[draft] = task
        task.add_done_callback(lambda done: self._finished(draft, done))

    def _finished(self, draft: UUID, task: asyncio.Task[None]) -> None:
        if self._running.get(draft) is task:
            del self._running[draft]

    async def _guarded(self, tenant: UUID, draft: UUID, before: asyncio.Task[None] | None) -> None:
        if before is not None:
            await asyncio.wait([before])
        async with self._slots:
            try:
                with TenantScope.enter(tenant):
                    await self.run(draft)
            except Exception:
                logger.exception("草稿 %s 的安全检查没有做完，稍后由巡检接着做", draft)

    async def sweep(self) -> None:
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                due = await session.execute(
                    select(SkillVersion.uuid, SkillVersion.tenant_uuid)
                    .where(SkillVersion.check_state == CheckState.PENDING.value, _unclaimed())
                    .order_by(SkillVersion.updated_at)
                    .limit(_SWEEP_MAX)
                )
                found = [(draft, tenant) for draft, tenant in due if draft not in self._running]
        for draft, tenant in found:
            self.kick(tenant, draft)

    async def aclose(self) -> None:
        tasks = list(self._running.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def run(self, draft: UUID) -> None:
        row = await self._claim(draft)
        if row is None:
            return
        try:
            await self._examine(row)
        except BaseException:
            await self._release(row)
            raise

    async def _claim(self, draft: UUID) -> SkillVersion | None:
        async with transaction(self._sessions) as session:
            taken = await session.execute(
                update(SkillVersion)
                .where(
                    SkillVersion.uuid == draft,
                    SkillVersion.check_state == CheckState.PENDING.value,
                    _unclaimed(),
                )
                .values(check_claimed_at=utcnow())
                .execution_options(synchronize_session=False)
            )
            if not affected(taken):
                return None
            return await session.scalar(select(SkillVersion).where(SkillVersion.uuid == draft))

    async def _examine(self, row: SkillVersion) -> None:
        targets = list({x.subject: x for x in targets_of(row)}.values())
        async with self._sessions() as session:
            known = await CheckResults(session).of([x.subject for x in targets])
        todo = [x for x in targets if x.subject not in known or not known[x.subject].settled]
        if todo:
            files = await SkillStore(self._storage()).read_tree(row.storage_key)
            await _Round(self, row, Material(files, row.description), known).run(todo)
        await self._finish(row)

    async def examine(
        self,
        row: SkillVersion,
        target: Target,
        material: Material,
        known: CheckResult | None,
        down: str | None,
    ) -> CheckResult:
        scripts = [f["path"] for f in row.files if f.get("kind") == "script"]
        return await self._check.examine(target, material, scripts, known, down=down)

    async def keep(self, row: SkillVersion, result: CheckResult) -> bool:
        async with transaction(self._sessions) as session:
            await CheckResults(session).save([result])
            renewed = await session.execute(
                update(SkillVersion)
                .where(SkillVersion.uuid == row.uuid, SkillVersion.content_hash == row.content_hash)
                .values(check_claimed_at=utcnow())
                .execution_options(synchronize_session=False)
            )
            return bool(affected(renewed))

    async def _finish(self, row: SkillVersion) -> None:
        await self._settle(row, check_state=CheckState.DONE.value, check_claimed_at=None)

    async def _release(self, row: SkillVersion) -> None:
        await self._settle(row, check_claimed_at=None)

    async def _settle(self, row: SkillVersion, **values: object) -> None:
        async with transaction(self._sessions) as session:
            await session.execute(
                update(SkillVersion)
                .where(SkillVersion.uuid == row.uuid, SkillVersion.content_hash == row.content_hash)
                .values(**values)
                .execution_options(synchronize_session=False)
            )


class _Round:
    def __init__(
        self,
        runner: CheckRunner,
        row: SkillVersion,
        material: Material,
        known: Mapping[Subject, CheckResult],
    ) -> None:
        self._runner, self._row = runner, row
        self._material, self._known = material, known
        self._slots = asyncio.Semaphore(_FILES_AT_ONCE)
        self._down: str | None = None
        self._stale = False

    async def run(self, targets: list[Target]) -> None:
        async with asyncio.TaskGroup() as group:
            # 逐个：每个文件单独问一次大模型，问完就存，重启以后不用重做
            for target in targets:
                group.create_task(self._one(target))

    async def _one(self, target: Target) -> None:
        async with self._slots:
            if self._stale:
                return
            result = await self._runner.examine(
                self._row, target, self._material, self._known.get(target.subject), self._down
            )
            if result.model_state is ModelState.UNAVAILABLE:
                self._down = result.problem
            self._stale = not await self._runner.keep(self._row, result)


class DraftCheckJob(Job):
    type = "skill.draft_check"
    description = t("job.draftCheck")

    def __init__(self, runner: CheckRunner) -> None:
        self._runner = runner

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._runner.sweep()


def _unclaimed() -> ColumnElement[bool]:
    return or_(
        SkillVersion.check_claimed_at.is_(None), SkillVersion.check_claimed_at < utcnow() - LEASE
    )
