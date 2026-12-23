"""GrantService：项目权限的唯一入口（c4-model/coderepo/code-grants.html）。

项目、成员、角色、到期日都在实例上，本领域一样不存：看就现取，改就直接写到实例。

    列项目     实例只读以上：实例上的全部项目（实例的搜索和分页）；其他人：按他的身份请实例筛出
              「能管成员的项目」（GitLab 用 sudo + min_access_level）
    看成员     有效成员（直接、继承、共享）和来源；对上的平台成员由入口按账号对应翻译
    加人       逐个 ensure（没账号且实例能建就当场建）→ 写到实例；授出的角色不高于自己；
              到期只 GitLab
    改、移除   只能改直接授权；继承、共享来的到对应的群组改

★ 不做跨项目的汇总（某人在所有项目上的权限、每个项目有几个成员）：要逐个项目调接口，这一期不做。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from atlas_base import utcnow

from ..access import InstanceLevel, MemberDirectory
from ..accounts import AccountService
from ..errors import Conflict, Forbidden, Invalid
from ..instances import (
    Capability,
    CodeHost,
    HostProject,
    Instance,
    InstanceRegistry,
    ProjectKind,
    ProjectRef,
)
from .policy import ActorRef, ManageDecision, ManagePolicy
from .roles import RoleSet
from .sources import MemberView, SourceResolver

__all__ = ["AddResult", "GrantService", "MembersPage", "ProjectsPage"]


@dataclass(frozen=True)
class ProjectsPage:
    items: list[HostProject]
    #: 是不是按他的身份筛过的（非实例管理员）
    filtered: bool
    #: 后面还有没有（实例不一定给总数）
    has_more: bool = False
    #: 为什么是空的（没有账号、实例不支持按人筛）
    notice: str | None = None


@dataclass(frozen=True)
class MembersPage:
    project: HostProject
    members: list[MemberView]
    decision: ManageDecision
    roles: RoleSet


@dataclass(frozen=True)
class AddResult:
    subject_uid: str
    username: str
    created_account: bool


class GrantService:
    def __init__(
        self, registry: InstanceRegistry, accounts: AccountService, directory: MemberDirectory
    ) -> None:
        self.registry = registry
        self.accounts = accounts
        self.directory = directory

    # ── 看

    async def projects(
        self,
        instance: Instance,
        actor: ActorRef,
        kind: ProjectKind,
        q: str | None = None,
        page: int = 1,
    ) -> ProjectsPage:
        host = await self.registry.host(instance)
        if actor.instance_level >= InstanceLevel.READ:
            found = await host.projects(kind, page, q)
            return ProjectsPage(found.items, filtered=False, has_more=found.has_more)
        account = await self.accounts.account_of(instance.instance_uuid, actor.uid)
        if account is None:
            return ProjectsPage(
                [], filtered=True, notice=f"你在 {instance.name} 上还没有关联的账号：请找实例管理员"
            )
        if not instance.can(Capability.FILTER_BY_USER):
            return ProjectsPage(
                [],
                filtered=True,
                notice=instance.host_kind.cannot_reason(Capability.FILTER_BY_USER),
            )
        found = await host.projects(kind, page, q, manageable_by=account.remote_user_id)
        return ProjectsPage(found.items, filtered=True, has_more=found.has_more)

    async def _decide(
        self, instance: Instance, host: CodeHost, ref: ProjectRef, actor: ActorRef
    ) -> tuple[ManageDecision, RoleSet]:
        roles = RoleSet.of(instance.host_kind)
        account = await self.accounts.account_of(instance.instance_uuid, actor.uid)
        return await ManagePolicy.decide(actor, host, ref, account, roles), roles

    async def members(self, instance: Instance, ref: ProjectRef, actor: ActorRef) -> MembersPage:
        host = await self.registry.host(instance)
        project = await host.project(ref)
        decision, roles = await self._decide(instance, host, ref, actor)
        if not decision.can_view:
            raise Forbidden("PROJECT_FORBIDDEN", "你不是这个项目的成员，也没有这个实例的只读权限")
        members = await SourceResolver.resolve(host, project, roles)
        return MembersPage(project, members, decision, roles)

    # ── 改

    def _check_expiry(self, instance: Instance, expires_on: date | None) -> None:
        if expires_on is None:
            return
        if not instance.can(Capability.EXPIRE):
            raise Invalid("EXPIRY_UNSUPPORTED", instance.host_kind.cannot_reason(Capability.EXPIRE))
        if expires_on <= utcnow().date():
            raise Invalid("EXPIRY_IN_PAST", "到期日要在今天之后")

    async def add(
        self,
        instance: Instance,
        ref: ProjectRef,
        subjects: list[str],
        role: str,
        expires_on: date | None,
        actor: ActorRef,
    ) -> list[AddResult]:
        if not subjects:
            raise Invalid("SUBJECTS_REQUIRED", "要选至少一个成员")
        host = await self.registry.host(instance, write=True)
        decision, roles = await self._decide(instance, host, ref, actor)
        decision.require_manage(roles)
        decision.require_grantable(roles, role)
        self._check_expiry(instance, expires_on)
        results: list[AddResult] = []
        wanted = list(dict.fromkeys(subjects))
        existing = await self.accounts.of_subjects(instance.instance_uuid, wanted)
        # 逐个：实例没有一次加一批成员的接口（一次最多 50 人，见 AddMembersIn）
        for subject in wanted:
            account, created = existing.get(subject), False
            if account is None:
                # 实例能建就当场建（对应马上提交）；实例拒绝加成员时，建好的账号留着
                account, created = await self.accounts.ensure(instance, subject, actor.uid)
            await host.put_member(ref, account.remote_user_id, role, expires_on)
            results.append(AddResult(subject, account.username, created))
        return results

    @staticmethod
    async def _direct_target(
        host: CodeHost,
        ref: ProjectRef,
        remote_user_id: str,
        decision: ManageDecision,
        roles: RoleSet,
    ) -> None:
        target = await host.member(ref, remote_user_id, effective=False)
        if target is None:
            raise Conflict(
                "NOT_DIRECT_MEMBER", "他不是这里的直接成员：继承和共享来的权限要到对应的群组上改"
            )
        if roles.rank(target.role) > roles.rank(decision.max_role):
            raise Forbidden("TARGET_ROLE_TOO_HIGH", "他的角色比你高，你不能改他")

    async def change(
        self,
        instance: Instance,
        ref: ProjectRef,
        remote_user_id: str,
        role: str,
        expires_on: date | None,
        actor: ActorRef,
    ) -> None:
        host = await self.registry.host(instance, write=True)
        decision, roles = await self._decide(instance, host, ref, actor)
        decision.require_manage(roles)
        decision.require_grantable(roles, role)
        self._check_expiry(instance, expires_on)
        await self._direct_target(host, ref, remote_user_id, decision, roles)
        await host.put_member(ref, remote_user_id, role, expires_on)

    async def remove(
        self, instance: Instance, ref: ProjectRef, remote_user_id: str, actor: ActorRef
    ) -> None:
        host = await self.registry.host(instance, write=True)
        decision, roles = await self._decide(instance, host, ref, actor)
        decision.require_manage(roles)
        await self._direct_target(host, ref, remote_user_id, decision, roles)
        await host.remove_member(ref, remote_user_id)
