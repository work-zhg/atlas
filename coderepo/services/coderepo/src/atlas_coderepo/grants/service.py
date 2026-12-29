from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from atlas_base import utcnow

from ..access import Level, MemberDirectory
from ..accounts import AccountService
from ..errors import Conflict, Forbidden, Invalid
from ..i18n import t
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
    filtered: bool
    has_more: bool = False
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

    async def projects(
        self,
        instance: Instance,
        actor: ActorRef,
        kind: ProjectKind,
        q: str | None = None,
        page: int = 1,
    ) -> ProjectsPage:
        host = await self.registry.host(instance)
        if actor.instance_level >= Level.READ:
            found = await host.projects(kind, page, q)
            return ProjectsPage(found.items, filtered=False, has_more=found.has_more)
        account = await self.accounts.account_of(instance.instance_uuid, actor.uid)
        if account is None:
            return ProjectsPage(
                [], filtered=True, notice=t("grant.noLinkedAccount", instance=instance.title)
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
            raise Forbidden("PROJECT_FORBIDDEN", t("grant.notMember"))
        members = await SourceResolver.resolve(host, project, roles)
        return MembersPage(project, members, decision, roles)

    def _check_expiry(self, instance: Instance, expires_on: date | None) -> None:
        if expires_on is None:
            return
        if not instance.can(Capability.EXPIRE):
            raise Invalid("EXPIRY_UNSUPPORTED", instance.host_kind.cannot_reason(Capability.EXPIRE))
        if expires_on <= utcnow().date():
            raise Invalid("EXPIRY_IN_PAST", t("grant.expiryPast"))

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
            raise Invalid("SUBJECTS_REQUIRED", t("grant.subjectRequired"))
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
            raise Conflict("NOT_DIRECT_MEMBER", t("grant.inherited"))
        if roles.rank(target.role) > roles.rank(decision.max_role):
            raise Forbidden("TARGET_ROLE_TOO_HIGH", t("grant.higherRole"))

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
