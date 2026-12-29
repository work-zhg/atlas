from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from atlas_servicekit import Said
from atlas_ucclient import Level, LevelName
from pydantic import BaseModel, Field, SecretStr

from ..access import Actor, Member, MemberDirectory, MemberKind
from ..accounts import Account, LinkState
from ..grants import MemberSource, MemberView, Role, RoleSet
from ..instances import (
    CAPABILITY_TEXT,
    HEALTH_TEXT,
    Capability,
    Health,
    HostInfo,
    HostKind,
    HostProject,
    HostUser,
    HumanUsernameRule,
    Instance,
    ProjectKind,
)
from ..keys import RemoteKey
from ..platform import Outcome


class RoleOut(BaseModel):
    key: str
    name: Said
    en: str
    hint: Said
    grantable: bool

    @classmethod
    def of(cls, r: Role) -> RoleOut:
        return cls(key=r.key, name=r.name, en=r.en, hint=r.hint, grantable=r.grantable)


class CapabilityOut(BaseModel):
    key: Capability
    name: Said
    supported: bool
    reason: Said | None = None


def capabilities(kind: HostKind) -> list[CapabilityOut]:
    return [
        CapabilityOut(
            key=c,
            name=CAPABILITY_TEXT[c],
            supported=kind.can(c),
            reason=None if kind.can(c) else kind.cannot_reason(c),
        )
        for c in Capability
    ]


class SubjectOut(BaseModel):
    """平台成员。"""

    uid: str
    kind: MemberKind
    name: str
    account: str
    email: str | None = None
    dept: str | None = None
    owner_uid: str | None = None
    owner_name: str | None = None
    active: bool = True


async def subjects_out(
    members: Iterable[Member], directory: MemberDirectory
) -> dict[str, SubjectOut]:
    rows = list(members)
    owners = await directory.many(m.owner_uid for m in rows if m.owner_uid)
    return {
        m.uid: SubjectOut(
            uid=m.uid,
            kind=m.kind,
            name=m.name,
            account=m.account,
            email=m.email,
            dept=m.dept,
            owner_uid=m.owner_uid,
            owner_name=owners[m.owner_uid].name if m.owner_uid in owners else None,
            active=m.active,
        )
        for m in rows
    }


async def subject_out(m: Member, directory: MemberDirectory) -> SubjectOut:
    return (await subjects_out([m], directory))[m.uid]


class RemoteUserOut(BaseModel):
    id: str
    username: str
    name: str = ""
    email: str | None = None
    blocked: bool = False
    external: bool = False

    @classmethod
    def of(cls, u: HostUser) -> RemoteUserOut:
        return cls(
            id=u.id,
            username=u.username,
            name=u.name,
            email=u.email,
            blocked=u.blocked,
            external=u.external,
        )


class AccountOut(BaseModel):
    account_uuid: UUID
    instance_uuid: UUID
    remote_user_id: str
    username: str
    state: LinkState
    created_by_platform: bool
    linked_by: str | None = None
    linked_at: datetime | None = None

    @classmethod
    def of(cls, a: Account) -> AccountOut:
        return cls(
            account_uuid=a.account_uuid,
            instance_uuid=a.instance_uuid,
            remote_user_id=a.remote_user_id,
            username=a.username,
            state=LinkState(a.state),
            created_by_platform=a.created_by_platform,
            linked_by=a.linked_by,
            linked_at=a.linked_at,
        )


class MeOut(BaseModel):
    uid: str
    name: str
    all_level: LevelName
    can_connect: bool


class InstanceOut(BaseModel):
    instance_uuid: UUID
    kind: HostKind
    kind_title: str
    name: Said
    base_url: str
    ssh_endpoint: str | None
    health: Health
    health_text: Said
    health_reason: Said | None
    health_since: datetime | None
    level: LevelName
    capabilities: list[CapabilityOut]
    roles: list[RoleOut]
    manage_role: str
    credential_hint: str | None = None
    credential_expires_at: datetime | None = None
    github_app_id: int | None = None
    github_installation_id: int | None = None
    human_username_rule: HumanUsernameRule | None = None
    agent_prefix: str | None = None
    agent_mail_domain: str | None = None
    created_by: str | None = None
    created_at: datetime | None = None

    @classmethod
    def of(cls, i: Instance, actor: Actor) -> InstanceOut:
        level = actor.level(i.instance_uuid)
        roles = RoleSet.of(i.host_kind)
        out = cls(
            instance_uuid=i.instance_uuid,
            kind=i.host_kind,
            kind_title=i.host_kind.label,
            name=i.title,
            base_url=i.base_url,
            ssh_endpoint=i.ssh_endpoint,
            health=i.health_state,
            health_text=HEALTH_TEXT[i.health_state],
            health_reason=i.problem,
            health_since=i.health_since,
            level=level.code,
            capabilities=capabilities(i.host_kind),
            roles=[RoleOut.of(r) for r in roles.roles],
            manage_role=roles.manage,
        )
        if level >= Level.READ:
            out = out.model_copy(
                update={
                    "credential_hint": i.credential_hint,
                    "credential_expires_at": i.credential_expires_at,
                    "github_app_id": i.github_app_id,
                    "github_installation_id": i.github_installation_id,
                    "human_username_rule": HumanUsernameRule(i.human_username_rule),
                    "agent_prefix": i.agent_prefix,
                    "agent_mail_domain": i.agent_mail_domain,
                    "created_by": i.created_by,
                    "created_at": i.created_at,
                }
            )
        return out


class TestIn(BaseModel):
    kind: HostKind
    base_url: str = Field(min_length=1, max_length=500)
    secret: SecretStr
    github_app_id: int | None = None
    github_installation_id: int | None = None


class ConnectIn(TestIn):
    name: str = Field("", max_length=100)
    human_username_rule: HumanUsernameRule = HumanUsernameRule.SAME_AS_ACCOUNT
    agent_prefix: str = Field("atlas-", max_length=32)
    agent_mail_domain: str = Field("", max_length=200)


class PatchIn(BaseModel):
    name: str | None = Field(None, max_length=100)
    human_username_rule: HumanUsernameRule | None = None
    agent_prefix: str | None = Field(None, max_length=32)
    agent_mail_domain: str | None = Field(None, max_length=200)


class CredentialIn(BaseModel):
    secret: SecretStr
    github_installation_id: int | None = None


class HostInfoOut(BaseModel):
    kind: HostKind
    version: str
    holder: str
    is_admin: bool
    scopes: list[str] | None
    ssh_endpoint: str | None
    expires_at: date | None
    problems: list[Said]
    warnings: list[Said]
    capabilities: list[CapabilityOut]

    @classmethod
    def of(cls, info: HostInfo) -> HostInfoOut:
        return cls(
            kind=info.kind,
            version=info.version,
            holder=info.holder,
            is_admin=info.is_admin,
            scopes=info.scopes,
            ssh_endpoint=info.ssh_endpoint,
            expires_at=info.expires_at,
            problems=info.problems,
            warnings=info.warnings,
            capabilities=capabilities(info.kind),
        )


class ProjectOut(BaseModel):
    kind: ProjectKind
    id: str
    path: str
    name: str
    description: str
    web_url: str

    @classmethod
    def of(cls, p: HostProject) -> ProjectOut:
        return cls(
            kind=p.ref.kind,
            id=p.ref.id,
            path=p.path,
            name=p.name,
            description=p.description,
            web_url=p.web_url,
        )


class ProjectsOut(BaseModel):
    items: list[ProjectOut]
    page: int
    has_more: bool
    filtered: bool
    notice: Said | None = None


class GroupRefOut(BaseModel):
    path: str
    max_role: str | None = None


class ProjectDetailOut(ProjectOut):
    ancestors: list[GroupRefOut]
    shares: list[GroupRefOut]


class MemberRowOut(BaseModel):
    remote_user_id: str
    username: str
    role: str
    expires_on: date | None
    source: MemberSource
    source_path: str | None
    direct_role: str | None
    blocked: bool
    subject: SubjectOut | None = None


def member_row(v: MemberView, subject: SubjectOut | None) -> MemberRowOut:
    return MemberRowOut(
        remote_user_id=v.remote_user_id,
        username=v.username,
        role=v.role,
        expires_on=v.expires_on,
        source=v.source,
        source_path=v.source_path,
        direct_role=v.direct_role,
        blocked=v.blocked,
        subject=subject,
    )


class MembersOut(BaseModel):
    project: ProjectDetailOut
    members: list[MemberRowOut]
    unmatched: list[MemberRowOut]
    can_manage: bool
    max_role: str | None
    my_role: str | None
    roles: list[RoleOut]
    manage_role: str


class AddMembersIn(BaseModel):
    subjects: list[str] = Field(min_length=1, max_length=50)
    role: str
    expires_on: date | None = None


class AddResultOut(BaseModel):
    subject_uid: str
    username: str
    created_account: bool


class ChangeMemberIn(BaseModel):
    role: str
    expires_on: date | None = None


class DirectoryRowOut(BaseModel):
    subject: SubjectOut
    account: AccountOut | None = None


class UnmatchedPageOut(BaseModel):
    items: list[RemoteUserOut]
    next_cursor: int | None = None


class DirectoryPageOut(BaseModel):
    items: list[DirectoryRowOut]
    total: int
    without_account: int


class KeyOut(BaseModel):
    id: str
    title: str
    fingerprint: str | None
    type: str | None
    created_at: datetime | None
    from_atlas: bool

    @classmethod
    def of(cls, k: RemoteKey) -> KeyOut:
        return cls(
            id=k.id,
            title=k.title,
            fingerprint=k.fingerprint,
            type=k.type_label,
            created_at=k.created_at,
            from_atlas=k.from_atlas,
        )


class MemberDetailOut(BaseModel):
    subject: SubjectOut
    account: AccountOut | None = None
    remote: RemoteUserOut | None = None
    keys: list[KeyOut] | None = None
    error: Said | None = None
    unreachable: bool = False


class CreateAccountIn(BaseModel):
    username: str | None = Field(None, max_length=100)


class LinkIn(BaseModel):
    remote_user_id: str = Field(min_length=1, max_length=64)


class LinkSubjectIn(BaseModel):
    subject_uid: str = Field(min_length=1, max_length=64)


class InviteIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)


class AddKeyIn(BaseModel):
    public_key: str = Field(min_length=1, max_length=20_000)
    title: str | None = Field(None, max_length=255)


class CandidateOut(BaseModel):
    remote: RemoteUserOut
    subject: SubjectOut


class PairIn(BaseModel):
    remote_user_id: str
    subject_uid: str


class ConfirmIn(BaseModel):
    pairs: list[PairIn] = Field(min_length=1, max_length=500)


class BlockResultOut(BaseModel):
    instance_uuid: UUID
    instance_name: Said
    username: str
    outcome: Literal["done", "skipped", "failed"]
    reason: Said | None = None


class InternalInstanceOut(BaseModel):
    instance_id: UUID
    name: Said
    kind: str
    base_url: str
    ssh_endpoint: str | None
    can_create: bool
    can_manage_keys: bool
    healthy: bool


class InternalAccountOut(BaseModel):
    account_uuid: UUID
    instance_id: UUID
    instance_name: Said
    username: str
    state: LinkState
    created_by_platform: bool
    external: bool | None = None


class InternalCreateAccountIn(BaseModel):
    instance_id: UUID
    username: str | None = Field(None, max_length=100)


class InternalAddKeyIn(BaseModel):
    instance_id: UUID
    public_key: str = Field(min_length=1, max_length=20_000)
    title: str | None = Field(None, max_length=255)


class InternalKeyOut(BaseModel):
    remote_key_id: str
    title: str
    fingerprint: str | None


class GitSubjectIn(BaseModel):
    uid: UUID
    account: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=100)
    active: bool


class GitAccountsIn(BaseModel):
    tenant_code: str = Field(min_length=1, max_length=32)
    tenant_name: str = Field(min_length=1, max_length=100)
    subjects: list[GitSubjectIn] = Field(min_length=1, max_length=50)


class GitAccountOut(BaseModel):
    uid: UUID
    outcome: Outcome
    reason: Said | None


class GitTokenOut(BaseModel):
    instance_id: UUID
    base_url: str
    path_prefix: str
    username: str
    token: str = Field(repr=False)
