from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Level
from ..accounts import AccountRepository
from ..errors import CodeRepoError, Conflict, Forbidden, Invalid, NotFound
from ..i18n import t
from ..instances import (
    FileHost,
    HostFactory,
    HostKind,
    HostProject,
    HostRepo,
    Instance,
    InstanceRepository,
    ProjectKind,
    ProjectRef,
    PushRule,
)
from .levels import level_of
from .limits import RepoLimits
from .members import RepoMember, members_of
from .model import ManagedRepo
from .pushes import Pushes
from .repository import RepoRepository

__all__ = ["Adoption", "AdoptionPlan", "Choices", "RepoChoice"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RepoChoice:
    instance: Instance
    project: HostProject
    used_by: ManagedRepo | None


@dataclass(frozen=True)
class Choices:
    items: list[RepoChoice]
    more: bool
    notices: list[str]


@dataclass(frozen=True)
class AdoptionPlan:
    instance: Instance
    repo: HostRepo
    push_rule: PushRule
    members: list[RepoMember]
    too_many_files: bool
    used_by: ManagedRepo | None


class Adoption:
    def __init__(
        self, session: AsyncSession, factory: HostFactory, limits: RepoLimits, pushes: Pushes
    ) -> None:
        self.session = session
        self.rows = RepoRepository(session)
        self.instances = InstanceRepository(session)
        self.accounts = AccountRepository(session)
        self._factory = factory
        self._limits = limits
        self._pushes = pushes

    async def choices(self, uid: str, q: str | None, page: int) -> Choices:
        items: list[RepoChoice] = []
        notices: list[str] = []
        more = False
        # 逐个：企业接入的代码仓库一般只有一两个，各问各的
        for instance in await self.instances.list():
            if instance.host_kind is not HostKind.GITEA:
                label = instance.host_kind.label
                notices.append(t("adopt.unsupported", instance=instance.title, label=label))
                continue
            account = await self.accounts.by_subject(instance.instance_uuid, uid)
            if account is None:
                notices.append(t("adopt.noAccount", instance=instance.title))
                continue
            try:
                host = await self._factory.files(instance)
                found = await host.projects(
                    ProjectKind.PROJECT, page, q, manageable_by=account.remote_user_id
                )
            except CodeRepoError as exc:
                logger.warning("列 %s 的仓库没成：%s", instance.name, exc.message)
                notices.append(t("adopt.unreachable", instance=instance.title))
                continue
            used = await self.rows.by_remotes(
                instance.instance_uuid, [p.ref.id for p in found.items]
            )
            items += [RepoChoice(instance, p, used.get(p.ref.id)) for p in found.items]
            more = more or found.has_more
        return Choices(items, more, notices)

    async def plan(self, uid: str, instance_uuid: UUID, remote_id: str) -> AdoptionPlan:
        instance, host = await self._reach(instance_uuid)
        ref = ProjectRef(ProjectKind.PROJECT, remote_id)
        await self._require_owner(instance, host, ref, uid)
        repo = await host.repo(remote_id)
        used = await self.rows.by_remotes(instance_uuid, [remote_id])
        found = await members_of(self.accounts, instance, host, ref, inherited=True)
        members = [m for m in found if m.level is not Level.NONE]
        return AdoptionPlan(
            instance,
            repo,
            await host.push_rule(repo.path, repo.default_branch),
            members,
            await self._too_many(host, repo),
            used.get(remote_id),
        )

    async def adopt(
        self, app: str, key: str, uid: str, instance_uuid: UUID, remote_id: str
    ) -> HostRepo:
        mine = (await self.rows.of_app(app, [key])).get(key)
        instance, host = await self._reach(instance_uuid)
        if mine is not None:
            if (mine.instance_uuid, mine.remote_id) != (instance_uuid, remote_id):
                raise Conflict("REPO_KEY_TAKEN", t("adopt.keyTaken"))
            return await host.repo(remote_id)
        await self._require_owner(instance, host, ProjectRef(ProjectKind.PROJECT, remote_id), uid)
        repo = await host.repo(remote_id)
        if await self._too_many(host, repo):
            raise Invalid(
                "REPO_TOO_LARGE",
                t("adopt.tooManyFiles", count=self._limits.max_files),
                limit=self._limits.max_files,
            )
        row = ManagedRepo(
            app=app,
            app_key=key,
            instance_uuid=instance_uuid,
            name=repo.name,
            remote_id=remote_id,
            path=repo.path,
            branch=repo.default_branch,
        )
        self.rows.add(row)
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise Conflict("REPO_USED", t("adopt.taken")) from exc
        await self._pushes.subscribe(host, row)
        return repo

    async def _reach(self, instance_uuid: UUID) -> tuple[Instance, FileHost]:
        instance = await self.instances.get(instance_uuid)
        if instance is None:
            raise NotFound("INSTANCE_NOT_FOUND", t("adopt.missing"))
        return instance, await self._factory.files(instance)

    async def _require_owner(
        self, instance: Instance, host: FileHost, ref: ProjectRef, uid: str
    ) -> None:
        account = await self.accounts.by_subject(instance.instance_uuid, uid)
        found = await host.member(ref, account.remote_user_id) if account is not None else None
        if found is None or level_of(instance.host_kind, found.role) < Level.OWNER:
            raise Forbidden("NOT_REPO_OWNER", t("adopt.ownerOnly"))

    async def _too_many(self, host: FileHost, repo: HostRepo) -> bool:
        head = None if repo.empty else await host.head(repo.path, repo.default_branch)
        if head is None:
            return False
        return await host.tree(repo.path, head, limit=self._limits.max_files) is None
