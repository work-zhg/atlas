from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from atlas_lifecycle import Background
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import (
    AccessControl,
    Caller,
    EditDecision,
    EditRefusal,
    Level,
    ProjectStatus,
    Visibility,
)
from ..content import ContentService, Head, Tree
from ..errors import Conflict, Invalid, NotFound, WikiError
from ..i18n import t
from ..members import MemberService
from ..repo import RepoHost, RepoRef
from .adoption import Adoption, private_only
from .creation import ProjectCreation
from .model import Checkout, CreateStep, Origin, Project
from .ports import HeadMoved
from .repository import ProjectRepository

__all__ = ["ProjectService"]

_REMEMBER_EVERY = timedelta(minutes=5)


class ProjectService:
    def __init__(
        self,
        session: AsyncSession,
        access: AccessControl,
        members: MemberService,
        host: RepoHost,
        content: ContentService,
        creation: ProjectCreation,
        moved: HeadMoved,
        background: Background,
    ) -> None:
        self.session = session
        self.repo = ProjectRepository(session)
        self.adoption = Adoption(session, access, host)
        self._access = access
        self._members = members
        self._host = host
        self._content = content
        self._creation = creation
        self._moved = moved
        self._background = background

    async def create(
        self,
        caller: Caller,
        name: str,
        description: str,
        visibility: Visibility,
        repo: RepoRef | None = None,
    ) -> Project:
        self._access.require_create(caller)
        adopting = await self.adoption.prepare(caller, repo, visibility) if repo else None
        project = Project(
            name=_name(name),
            description=description.strip(),
            visibility=visibility,
            origin=Origin.ADOPTED if adopting else Origin.CREATED,
            adopting=adopting,
            status=ProjectStatus.CREATING,
            step=CreateStep.GRANT,
            created_by=UUID(caller.auth_uid),
        )
        self.repo.add(project)
        await self.session.commit()
        self._start(project)
        self._access.forget(caller)
        return project

    def _start(self, project: Project) -> None:
        self._background.spawn(self._creation.run(project.project_uuid), name="新建 Wiki 项目")

    async def retry(self, project: Project) -> None:
        if project.status != ProjectStatus.CREATING:
            return
        project.problem = None
        await self.session.commit()
        self._start(project)

    async def view(self, caller: Caller, project_uuid: UUID) -> tuple[Project, Level]:
        project = await self.repo.get(project_uuid)
        mine = project is not None and project.created_by == UUID(caller.auth_uid)
        if project is None or (project.status == ProjectStatus.CREATING and not mine):
            raise NotFound("PROJECT_NOT_FOUND", t("project.missing"))
        if project.status == ProjectStatus.CREATING:
            return project, Level.OWNER
        return project, await self._access.require_view(caller, project)

    async def opened(self, caller: Caller, project_uuid: UUID) -> tuple[Project, Level]:
        project, level = await self.view(caller, project_uuid)
        if project.status == ProjectStatus.CREATING:
            raise Conflict("PROJECT_NOT_READY", t("refusal.notReady"))
        return project, level

    async def owned(self, caller: Caller, project_uuid: UUID) -> Project:
        project, _ = await self.view(caller, project_uuid)
        if project.status != ProjectStatus.CREATING:
            await self._access.require_owner(caller, project)
        return project

    async def head(self, project: Project) -> Head:
        try:
            head = await self._content.head(project.project_uuid, project.last_head)
        except WikiError as exc:
            if exc.code == "REPO_MISSING" and project.status != ProjectStatus.MISSING:
                project.status = ProjectStatus.MISSING
                await self.session.commit()
            raise
        if project.status == ProjectStatus.MISSING:
            project.status = ProjectStatus.READY
        if not head.stale:
            self._remember(project, head)
        return head

    @staticmethod
    def _remember(project: Project, head: Head) -> None:
        known = project.last_commit_at
        if project.last_commit != head.commit_id or known is None:
            project.last_commit, project.last_commit_at = head.commit_id, head.at
        elif head.at - known > _REMEMBER_EVERY:
            project.last_commit_at = head.at

    async def tree(self, project: Project) -> tuple[Head, Tree]:
        head = await self.head(project)
        if head.commit_id is None:
            return head, Tree("", [])
        return head, await self.tree_at(project, head.commit_id)

    async def tree_at(self, project: Project, commit: str) -> Tree:
        return await self._content.tree(project.project_uuid, commit)

    async def decision(self, caller: Caller, project: Project, *, stale: bool) -> EditDecision:
        decision = await self._access.edit(caller, project)
        if decision.allowed and stale:
            return EditDecision(decision.level, EditRefusal.GIT_DOWN)
        return decision

    async def checkout(self, caller: Caller, project: Project, level: Level) -> Checkout:
        if project.adopted:
            await self._members.admit(
                project.project_uuid, UUID(caller.auth_uid), visitor=level < Level.READ
            )
        at = await self._host.info(project.project_uuid)
        return Checkout(
            project.project_uuid,
            project.name,
            level,
            at.clone_url,
            at.ssh_url,
            at.default_branch,
        )

    async def update(self, project: Project, name: str | None, description: str | None) -> None:
        if name is not None and _name(name) != project.name:
            project.name = _name(name)
            await self._access.uc.rename(project.project_uuid, project.name)
        if description is not None:
            project.description = description.strip()

    async def set_visibility(self, project: Project, visibility: Visibility) -> None:
        if project.visibility == visibility:
            return
        if project.adopted and visibility is Visibility.PRIVATE:
            private_only((await self._host.info(project.project_uuid)).open_to_all)
        project.visibility = visibility
        await self._members.open_to_everyone(
            self.session, project.project_uuid, visibility is Visibility.PUBLIC
        )
        await self.session.commit()
        self.sync_members(project)

    def sync_members(self, project: Project) -> None:
        self._access.forget_all()
        self._background.spawn(self._members.sync(project.project_uuid), name="同步项目成员")

    async def archive(self, project: Project) -> None:
        if project.archived_at is None:
            project.archive(True)

    async def restore(self, project: Project) -> None:
        if project.archived_at is None:
            return
        project.archive(False)
        head = await self.head(project)
        if head.commit_id is not None:
            await self._moved(self.session, project.project_uuid, head.commit_id)

    async def remove(self, project: Project) -> None:
        if not project.removable:
            raise Conflict("PROJECT_NOT_MISSING", t("project.repoStillThere"))
        try:
            await self._host.forget(project.project_uuid)
        except WikiError as exc:
            if exc.code != "REPO_MISSING":
                raise
        await self._access.uc.drop(project.project_uuid)
        await self._members.forget(self.session, project.project_uuid)
        await self.repo.delete(project)
        self._access.forget_all()


def _name(raw: str) -> str:
    name = " ".join(raw.split())
    if not name:
        raise Invalid("NAME_REQUIRED", t("project.nameRequired"))
    return name
