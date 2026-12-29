from __future__ import annotations

import logging
from datetime import timedelta
from uuid import UUID

from atlas_base import SOURCE_LOCALE, SYSTEM_BUSY, utcnow
from atlas_jobs import Job, JobContext, NoParams
from atlas_servicekit import Sessions
from atlas_tenancy import TenantSweep
from atlas_ucclient import Grant
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import UserCenterGateway, Visibility
from ..errors import WikiError
from ..i18n import t
from ..locks import Locks
from ..members import MemberService
from ..repo import Author, CommitRequest, RepoHost, RepoInfo, RepoRef, repo_error
from .first_commit import first_files
from .model import Adopting, CreateStep, Project
from .naming import repo_name
from .ports import HeadMoved
from .repository import ProjectRepository

__all__ = ["CreationJob", "ProjectCreation"]

logger = logging.getLogger(__name__)

STUCK_AFTER = timedelta(minutes=1)
BATCH = 20


class ProjectCreation:
    def __init__(
        self,
        sessions: Sessions,
        host: RepoHost,
        uc: UserCenterGateway,
        members: MemberService,
        locks: Locks,
        moved: HeadMoved,
        *,
        mail_domain: str,
    ) -> None:
        self._sessions = sessions
        self._host = host
        self._uc = uc
        self._members = members
        self._locks = locks
        self._moved = moved
        self._mail_domain = mail_domain

    async def run(self, project_uuid: UUID) -> None:
        async with self._locks.hold("create", project_uuid) as held:
            if not held:
                return
            # 逐个：一步做完记下，才做下一步
            while await self._step(project_uuid):
                pass
        async with self._sessions() as session:
            project = await ProjectRepository(session).get(project_uuid)
        if project is None or not project.ready:
            return
        if project.adopted:
            await self._members.compare_with_git(project_uuid)
        else:
            await self._members.sync(project_uuid)

    async def _step(self, project_uuid: UUID) -> bool:
        async with self._sessions() as session:
            project = await ProjectRepository(session).get(project_uuid)
            if project is None or project.step is None:
                return False
            try:
                await self._do(CreateStep(project.step), project, session)
            except Exception as exc:
                known = isinstance(exc, WikiError)
                if not known:
                    logger.exception("新建项目 %s 停在「%s」", project_uuid, project.step)
                await session.rollback()
                project = await ProjectRepository(session).get(project_uuid)
                if project is not None:
                    project.fail(exc.message if isinstance(exc, WikiError) else SYSTEM_BUSY)
                    await session.commit()
                return False
            project.advance()
            more = project.step is not None
            await session.commit()
            return more

    async def _do(self, step: CreateStep, project: Project, session: AsyncSession) -> None:
        match step:
            case CreateStep.GRANT:
                await self._uc.register(project.project_uuid, project.name, str(project.created_by))
            case CreateStep.REPO:
                made = (
                    await self._adopt(project, project.adopting)
                    if project.adopting is not None
                    else await self._host.create(
                        project.project_uuid, repo_name(project.name), project.description
                    )
                )
                project.repo_path, project.default_branch = made.path, made.default_branch
            case CreateStep.FIRST_COMMIT:
                creator = str(project.created_by)
                people = await self._uc.users([creator])
                name = people[creator]["name"] if creator in people else creator
                locale = people[creator]["locale"] if creator in people else SOURCE_LOCALE
                commit = await self._host.commit(
                    project.project_uuid,
                    CommitRequest(
                        project.project_uuid,
                        Author(name, f"{creator}@{self._mail_domain}"),
                        t("commit.newProject", name=project.name).to(locale),
                        first_files(project, locale),
                    ),
                )
                project.last_commit, project.last_commit_at = commit, utcnow()
                self._members.track(
                    session, project.project_uuid, project.visibility == Visibility.PUBLIC
                )
                await self._moved(session, project.project_uuid, commit)
            case CreateStep.IMPORT:
                await self._import(project, session)

    async def _adopt(self, project: Project, repo: Adopting) -> RepoInfo:
        ref = RepoRef(UUID(repo["instance_id"]), repo["remote_id"])
        return await self._host.adopt(project.project_uuid, str(project.created_by), ref)

    async def _import(self, project: Project, session: AsyncSession) -> None:
        uuid = project.project_uuid
        members = project.adopting["members"] if project.adopting is not None else {}
        if members:
            grants = [Grant.user(level, uid) for uid, level in members.items()]
            await self._uc.write_grants(uuid, grants, operator=str(project.created_by))
        project.push_rule = await self._host.push_rule(uuid)
        head = (await self._host.heads([uuid]))[uuid]
        if head.fault is not None:
            raise repo_error(head.fault)
        self._members.track(session, uuid, project.visibility == Visibility.PUBLIC, one_by_one=True)
        if head.commit is not None:
            project.last_commit, project.last_commit_at = head.commit, utcnow()
            await self._moved(session, uuid, head.commit)
        project.adopting = None


class CreationJob(Job):
    type = "wiki.create_project"
    description = t("job.finishCreating")

    def __init__(self, sessions: Sessions, creation: ProjectCreation) -> None:
        self._sessions = sessions
        self._creation = creation

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        async def fetch() -> list[tuple[UUID, UUID]]:
            async with self._sessions() as session:
                return await ProjectRepository(session).stuck(utcnow() - STUCK_AFTER, BATCH)

        await TenantSweep.each(fetch, self._creation.run)
