"""凭据管理（c4-model/agent/credentials/design-credentials.html · 入口组件的 HTTP 接口）。

主体用 owner 参数写：me（我的）、shared（共享，租户的）、agent:<智能体 id>（这个智能体的数字员工）。

    GET    /credential-owners                         左侧菜单：我、我是所有者的数字员工、共享
    GET    /credentials?owner=                        一个主体的凭据（非共享时附共享凭据和覆盖关系）
    POST   /credentials?owner=                        添加（register：同时登记到这些 coderepo 实例）
    POST   /credentials/inspect-ssh                   当场认私钥：类型、指纹、备注（不保存）
    PUT    /credentials/settings?owner=agent:<id>     数字员工的「使用共享凭据」
    GET    /credentials/repo-accounts?owner=          代码仓库账号（现问 coderepo）
    POST   /credentials/repo-accounts?owner=agent:<id>  为数字员工一键建账号
    GET    /credential-sites                          可选网站
    POST   /credential-sites/hosts/{host}/{port}/accept  主机身份变了：信任新身份
    GET    /credentials/{id}                          一条
    PATCH  /credentials/{id}                          修改，或启用 / 停用（{enabled}）
    POST   /credentials/{id}/rotate                   更换平台生成的 SSH 密钥
    DELETE /credentials/{id}                          删除（登记过的公钥一并从代码仓库账号上删掉）
    POST   /credentials/{id}/registrations            把 SSH 公钥登记到账号上：{instance_id}
    POST   /credentials/{id}/registrations/{rid}/retry  重试失败的登记、再删待删除的
    DELETE /credentials/{id}/registrations/{rid}      从实例上删掉这把公钥（密钥本身不动）
    GET    /agents/{id}/credential-summary            智能体编辑页的一行摘要

★ 人只管自己的；数字员工的归智能体的所有者；共享的人人能看、settings:manage 才能改。看不到的 404。
★ 没有原文：不能下载、接口里也不出现密文。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Any
from uuid import UUID

from atlas_tenancy import TenantScope
from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...auth.agent_access import AgentAccess
from ...auth.authz import PrincipalDep
from ...auth.principal import LEVEL_RANK, Principal
from ...config import get_settings
from ...credentials.delivery import UsageLog
from ...credentials.effective import EffectiveCredentials
from ...credentials.kinds import CredentialKind, CredentialKinds
from ...credentials.repo import RepoAccount, RepoAccounts, RepoInstance, make_client
from ...credentials.sites.service import SiteCatalog
from ...credentials.sites.values import Site, SiteRef, SshEndpoint
from ...credentials.store.access import OwnerAccess
from ...credentials.store.repository import CredentialRepository
from ...credentials.store.service import CredentialService, stored_sites
from ...credentials.store.values import CredentialInput, CredentialOwner, OwnerKind
from ...db.models import Agent, Credential, CredentialRepoKey
from ...db.session import SessionDep, fetch_one
from ...errors import AppError, Conflict, InvalidReference, NotFound
from ...schemas.credential import (
    AgentRepoAccountIn,
    AgentRepoAccountOut,
    CredentialIn,
    CredentialListOut,
    CredentialOut,
    CredentialOwnerOut,
    CredentialOwnersOut,
    CredentialPatchIn,
    CredentialRegistrationOut,
    CredentialSiteOut,
    CredentialSummaryOut,
    OwnerSettingIn,
    RegisterIn,
    RepoAccountOut,
    RepoInstanceOut,
    RepoOverviewOut,
    SharedCredentialOut,
    SiteListOut,
    SshInspectIn,
    SshInspectOut,
)

router = APIRouter(tags=["credentials"])


class _Wiring:
    """一次请求装好的凭据组件：凭据库（带判权、网站）、代码仓库账号（订阅凭据库的领域事件）。"""

    def __init__(self, request: Request, session: SessionDep) -> None:
        client = make_client(get_settings())
        self.session = session
        self.agents = AgentAccess(request.app.state.uc)
        self.sites = SiteCatalog(session, client)
        self.store = CredentialService(
            session, access=OwnerAccess(session, self.agents), sites=self.sites
        )
        self.repo = RepoAccounts(session, client, self.store)
        self.store.subscribe(self.repo)


WiringDep = Annotated[_Wiring, Depends(_Wiring)]
OwnerQuery = Annotated[str, Query(pattern=r"^(me|shared|agent:[0-9a-fA-F-]{36})$")]


async def _owner(session: AsyncSession, principal: Principal, ref: str) -> CredentialOwner:
    if ref == "me":
        return CredentialOwner.person(principal.uid)
    if ref == "shared":
        return CredentialOwner.tenant(TenantScope.require())
    agent = await _agent(session, UUID(ref.removeprefix("agent:")))
    if agent.digital_employee_uid is None:
        raise Conflict("这个智能体还没有数字员工，配不了凭据：请联系管理员回填")
    return CredentialOwner.employee(agent)


async def _agent(session: AsyncSession, agent_id: UUID) -> Agent:
    agent = await fetch_one(session, Agent, Agent.agent_uuid == agent_id)
    if agent is None:
        raise NotFound(f"智能体 {agent_id} 不存在", agent_id=str(agent_id))
    return agent


def _ref(owner: CredentialOwner) -> str:
    if owner.kind is OwnerKind.USER:
        return "me"
    if owner.kind is OwnerKind.TENANT:
        return "shared"
    return f"agent:{owner.agent_uuid}"


# ───────────────────────────── 出参


def registration_out(r: CredentialRepoKey) -> CredentialRegistrationOut:
    return CredentialRegistrationOut(
        id=r.registration_uuid,
        instance_id=r.instance_id,
        instance_name=r.instance_name,
        username=r.username,
        version=r.version,
        state=r.state,
        error=r.error,
    )


def _site_out(site: Site) -> CredentialSiteOut:
    return CredentialSiteOut(
        source=site.source.value,
        ref=site.ref.ref,
        name=site.name,
        ssh=str(site.ssh) if site.ssh else None,
        hosts=list(site.http_hosts),
        code_host=site.code_host is not None,
        add_key_url=site.add_key_url,
        instance_id=site.instance_id,
        can_manage_keys=site.can_manage_keys,
        healthy=site.healthy,
    )


async def _site_map(w: _Wiring, refs: set[SiteRef]) -> dict[SiteRef, Site]:
    """凭据上的网站 → Site。coderepo 连不上、实例断开了，就只显示编号。"""
    out: dict[SiteRef, Site] = {}
    for ref in sorted(refs, key=lambda r: (r.source.value, r.ref)):
        try:
            out[ref] = (await w.sites.resolve([ref]))[0]
        except AppError:
            out[ref] = Site.unknown(ref)
    return out


async def _outs(
    w: _Wiring, rows: Sequence[Credential], *, shared: bool = False
) -> list[CredentialOut]:
    if not rows:
        return []
    ids = [r.credential_uuid for r in rows]
    last = await UsageLog(w.session).last_used(ids)
    regs = await w.repo.registrations(ids)
    refs = {r.credential_uuid: stored_sites(r) for r in rows}
    sites = await _site_map(w, {ref for one in refs.values() for ref in one})
    endpoints = {s.ssh for s in sites.values() if s.ssh is not None}
    states = await w.sites.states(endpoints)
    out = []
    for r in rows:
        p: dict[str, Any] = dict(r.public or {})
        site_outs = []
        for ref in refs[r.credential_uuid]:
            site = sites[ref]
            o = _site_out(site)
            st = states.get(site.ssh) if site.ssh is not None and r.kind == "ssh" else None
            if st is not None:
                o.changed, o.fingerprints, o.pending = (
                    st.changed,
                    list(st.fingerprints),
                    list(st.pending),
                )
            site_outs.append(o)
        out.append(
            CredentialOut(
                id=r.credential_uuid,
                kind=r.kind,  # type: ignore[arg-type]
                name=r.name,
                enabled=r.enabled,
                version=r.version,
                sites=site_outs,
                key_type=p.get("key_type"),
                fingerprint=p.get("fingerprint"),
                public_key=p.get("public_key"),
                source=p.get("source"),
                repo=bool(p.get("repo")),
                tail=p.get("tail"),
                how=p.get("how"),
                username=p.get("username"),
                header=p.get("header"),
                secret=p.get("secret"),
                value=p.get("value"),
                path=p.get("path"),
                lines=p.get("lines"),
                note=p.get("note"),
                created_at=r.created_at,
                updated_at=r.updated_at,
                last_used_at=last.get(r.credential_uuid),
                registrations=[registration_out(x) for x in regs.get(r.credential_uuid, [])],
            )
        )
    return out


async def credential_out(w: _Wiring, row: Credential) -> CredentialOut:
    await w.session.flush()
    await w.session.refresh(row)  # created_at / updated_at 是库里给的
    return (await _outs(w, [row]))[0]


def _input(body: CredentialIn | CredentialPatchIn) -> CredentialInput:
    secret = body.secret
    private_key = getattr(body, "private_key", None)
    if private_key:
        secret = private_key
    passphrase = getattr(body, "passphrase", None)
    return CredentialInput(
        name=body.name,
        sites=tuple(SiteRef.of(s.source, s.ref) for s in body.sites)
        if body.sites is not None
        else None,
        secret=SecretStr(secret) if secret else None,
        passphrase=SecretStr(passphrase) if passphrase else None,
        username=body.username,
        how=body.how,
        header=body.header,
        secret_flag=body.secret_flag,
        note=body.note,
        generate=getattr(body, "generate", False),
    )


# ───────────────────────────── 主体


async def _my_employees(
    session: AsyncSession, agents: AgentAccess, principal: Principal
) -> list[Agent]:
    """我是所有者、以自己的身份运行、有数字员工的智能体。"""
    stmt = (
        select(Agent)
        .where(
            Agent.auth_subject == "agent",
            Agent.digital_employee_uid.is_not(None),
            Agent.status != "archived",
        )
        .order_by(Agent.created_at)
    )
    rows = list((await session.scalars(stmt)).all())
    vis = await agents.visibility(principal)
    if vis.all_:
        return rows
    owner = LEVEL_RANK["OWNER"]
    if LEVEL_RANK[vis.type_level] >= owner:
        return rows
    return [r for r in rows if LEVEL_RANK.get(vis.levels.get(r.agent_uuid, "NONE"), 0) >= owner]


@router.get("/credential-owners", response_model=CredentialOwnersOut)
async def owners(w: WiringDep, principal: PrincipalDep) -> CredentialOwnersOut:
    me = CredentialOwner.person(principal.uid)
    shared = CredentialOwner.tenant(TenantScope.require())
    employees = await _my_employees(w.session, w.agents, principal)
    emp_owners = [CredentialOwner.employee(a) for a in employees]
    counts = await CredentialRepository(w.session).count_of([me, shared, *emp_owners])
    return CredentialOwnersOut(
        me=CredentialOwnerOut(kind="me", ref="me", name=principal.name or "我", count=counts[me]),
        agents=[
            CredentialOwnerOut(
                kind="agent",
                ref=_ref(o),
                name=a.name,
                count=counts[o],
                agent_id=a.agent_uuid,
                avatar_key=a.avatar_key,
                use_shared=await w.store.use_shared(o),
            )
            for a, o in zip(employees, emp_owners, strict=True)
        ],
        shared=CredentialOwnerOut(
            kind="shared",
            ref="shared",
            name="共享凭据",
            count=counts[shared],
            can_manage=OwnerAccess.can_manage_shared(principal),
        ),
    )


async def _owner_out(
    w: _Wiring, principal: Principal, owner: CredentialOwner
) -> CredentialOwnerOut:
    if owner.kind is OwnerKind.USER:
        return CredentialOwnerOut(kind="me", ref="me", name=principal.name or "我")
    if owner.kind is OwnerKind.TENANT:
        return CredentialOwnerOut(
            kind="shared",
            ref="shared",
            name="共享凭据",
            can_manage=OwnerAccess.can_manage_shared(principal),
        )
    agent = await _agent(w.session, owner.agent_uuid)  # type: ignore[arg-type]
    return CredentialOwnerOut(
        kind="agent",
        ref=_ref(owner),
        name=agent.name,
        agent_id=agent.agent_uuid,
        avatar_key=agent.avatar_key,
        use_shared=await w.store.use_shared(owner),
    )


# ───────────────────────────── 列表、添加


@router.get("/credentials", response_model=CredentialListOut)
async def list_credentials(
    w: WiringDep, principal: PrincipalDep, owner: OwnerQuery = "me"
) -> CredentialListOut:
    who = await _owner(w.session, principal, owner)
    rows = await w.store.list(principal, who)
    out = CredentialListOut(owner=await _owner_out(w, principal, who), data=await _outs(w, rows))
    out.owner.count = len(rows)
    if who.kind is not OwnerKind.TENANT:
        shared_owner = CredentialOwner.tenant(TenantScope.require())
        shared_rows = [r for r in await w.store.repo.of_owner(shared_owner) if r.enabled]
        overrides = await EffectiveCredentials(w.session).overrides(who)
        names = {r.credential_uuid: r.name for r in rows}
        shared_outs = await _outs(w, shared_rows)
        for item in shared_outs:
            o = overrides.get(item.id)
            out.shared.append(
                SharedCredentialOut(
                    **item.model_dump(),
                    overridden_by=names.get(o.by.credential_uuid) if o else None,
                    partial=bool(o and not o.full),
                )
            )
    return out


@router.post("/credentials", response_model=CredentialOut, status_code=status.HTTP_201_CREATED)
async def add_credential(
    body: CredentialIn, w: WiringDep, principal: PrincipalDep, owner: OwnerQuery = "me"
) -> CredentialOut:
    who = await _owner(w.session, principal, owner)
    row = await w.store.add(principal, who, CredentialKind(body.kind), _input(body))
    for instance_id in dict.fromkeys(body.register_to):
        # 登记失败不回滚凭据：标在登记上，页面上能重试
        await w.repo.register(principal, row.credential_uuid, instance_id)
    return await credential_out(w, row)


@router.post("/credentials/inspect-ssh", response_model=SshInspectOut)
async def inspect_ssh(body: SshInspectIn) -> SshInspectOut:
    key = CredentialKinds().inspect_ssh(
        body.private_key, SecretStr(body.passphrase) if body.passphrase else None
    )
    return SshInspectOut(
        key_type=key.key_type,
        fingerprint=key.fingerprint,
        comment=key.comment,
        public_key=key.public_key,
    )


@router.put("/credentials/settings", response_model=CredentialOwnerOut)
async def set_owner_setting(
    body: OwnerSettingIn, w: WiringDep, principal: PrincipalDep, owner: OwnerQuery
) -> CredentialOwnerOut:
    who = await _owner(w.session, principal, owner)
    await w.store.set_use_shared(principal, who, body.use_shared)
    return await _owner_out(w, principal, who)


# ───────────────────────────── 代码仓库账号


def _instance_out(i: RepoInstance) -> RepoInstanceOut:
    return RepoInstanceOut(
        id=i.instance_id,
        name=i.name,
        kind=i.kind,
        base_url=i.base_url,
        ssh_endpoint=i.ssh_endpoint,
        can_create=i.can_create,
        can_manage_keys=i.can_manage_keys,
        healthy=i.healthy,
    )


def _account_out(a: RepoAccount) -> RepoAccountOut:
    return RepoAccountOut(
        instance_id=a.instance_id,
        instance_name=a.instance_name,
        username=a.username,
        state=a.state,
        created_by_platform=a.created_by_platform,
        external=a.external,
    )


@router.get("/credentials/repo-accounts", response_model=RepoOverviewOut)
async def repo_accounts(
    w: WiringDep, principal: PrincipalDep, owner: OwnerQuery = "me"
) -> RepoOverviewOut:
    who = await _owner(w.session, principal, owner)
    instances, accounts, error = await w.repo.overview(principal, who)
    return RepoOverviewOut(
        enabled=w.repo.enabled,
        instances=[_instance_out(i) for i in instances],
        accounts=[_account_out(a) for a in accounts],
        error=error,
    )


@router.post(
    "/credentials/repo-accounts",
    response_model=AgentRepoAccountOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_agent_account(
    body: AgentRepoAccountIn, w: WiringDep, principal: PrincipalDep, owner: OwnerQuery
) -> AgentRepoAccountOut:
    who = await _owner(w.session, principal, owner)
    agent = await _agent(w.session, who.agent_uuid) if who.agent_uuid else None
    if agent is None:
        raise InvalidReference("只能为数字员工建账号：owner 写 agent:<智能体 id>")
    account, row, reg = await w.repo.create_agent_account(
        principal, who, agent.name, body.instance_id, body.username
    )
    return AgentRepoAccountOut(
        account=_account_out(account),
        credential=await credential_out(w, row),
        registration=registration_out(reg),
    )


# ───────────────────────────── 网站


@router.get("/credential-sites", response_model=SiteListOut)
async def sites(w: WiringDep) -> SiteListOut:
    found, error = await w.sites.pickable()
    return SiteListOut(data=[_site_out(s) for s in found], error=error)


@router.post("/credential-sites/hosts/{host}/{port}/accept", response_model=CredentialSiteOut)
async def accept_host(
    host: str, port: int, w: WiringDep, principal: PrincipalDep
) -> CredentialSiteOut:
    """主机身份变了，用户确认是重装、迁移：改用新的。只有用了这台主机的人能点（看得到这条凭据）。"""
    endpoint = SshEndpoint.parse(host, port)
    await _require_user_of(w, principal, endpoint)
    state = await w.sites.accept_new(endpoint, principal.uid)
    site = Site.custom(endpoint)
    out = _site_out(site)
    out.fingerprints = list(state.fingerprints)
    return out


async def _require_user_of(w: _Wiring, principal: Principal, endpoint: SshEndpoint) -> None:
    """确认新身份要求操作人能管一条用于这台主机的 SSH 密钥（自己的、所有者的数字员工、共享）。"""
    slot = f"ssh:{endpoint.host}:{endpoint.port}"
    owners = [CredentialOwner.person(principal.uid)]
    if OwnerAccess.can_manage_shared(principal):
        owners.append(CredentialOwner.tenant(TenantScope.require()))
    owners += [
        CredentialOwner.employee(a) for a in await _my_employees(w.session, w.agents, principal)
    ]
    repo = CredentialRepository(w.session)
    for o in owners:
        if (await repo.holders(o, [slot])).get(slot) is not None:
            return
    raise NotFound(f"你没有用于 {endpoint} 的 SSH 密钥")


# ───────────────────────────── 按条


@router.get("/credentials/{credential_id}", response_model=CredentialOut)
async def get_credential(
    credential_id: UUID, w: WiringDep, principal: PrincipalDep
) -> CredentialOut:
    return await credential_out(w, await w.store.get(principal, credential_id))


@router.patch("/credentials/{credential_id}", response_model=CredentialOut)
async def update_credential(
    credential_id: UUID, body: CredentialPatchIn, w: WiringDep, principal: PrincipalDep
) -> CredentialOut:
    fields = body.model_dump(exclude_unset=True)
    if set(fields) == {"enabled"}:
        row = await w.store.set_enabled(principal, credential_id, bool(body.enabled))
    else:
        row = await w.store.update(principal, credential_id, _input(body))
        if body.enabled is not None:
            row = await w.store.set_enabled(principal, credential_id, body.enabled)
    return await credential_out(w, row)


@router.post("/credentials/{credential_id}/rotate", response_model=CredentialOut)
async def rotate_credential(
    credential_id: UUID, w: WiringDep, principal: PrincipalDep
) -> CredentialOut:
    """登记过代码仓库账号的：先登记新公钥，再删旧的（凭据库发出的 CredentialRotated）。"""
    return await credential_out(w, await w.store.rotate(principal, credential_id))


@router.delete("/credentials/{credential_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_credential(credential_id: UUID, w: WiringDep, principal: PrincipalDep) -> Response:
    """登记过代码仓库账号的：按公钥 id 删实例上的公钥；连不上标「待删除」，维护任务再删。"""
    await w.store.remove(principal, credential_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/credentials/{credential_id}/registrations",
    response_model=CredentialRegistrationOut,
    status_code=status.HTTP_201_CREATED,
)
async def register_key(
    credential_id: UUID, body: RegisterIn, w: WiringDep, principal: PrincipalDep
) -> CredentialRegistrationOut:
    return registration_out(await w.repo.register(principal, credential_id, body.instance_id))


@router.post(
    "/credentials/{credential_id}/registrations/{registration_id}/retry",
    response_model=CredentialRegistrationOut | None,
)
async def retry_registration(
    credential_id: UUID, registration_id: UUID, w: WiringDep, principal: PrincipalDep
) -> CredentialRegistrationOut | Response:
    row = await w.repo.retry(principal, credential_id, registration_id)
    return registration_out(row) if row is not None else Response(status_code=204)


@router.delete(
    "/credentials/{credential_id}/registrations/{registration_id}",
    response_model=CredentialRegistrationOut | None,
)
async def unregister_key(
    credential_id: UUID, registration_id: UUID, w: WiringDep, principal: PrincipalDep
) -> CredentialRegistrationOut | Response:
    """删掉了回 204；coderepo 连不上时回这条登记（待删除），维护任务会再删。"""
    row = await w.repo.unregister(principal, credential_id, registration_id)
    return registration_out(row) if row is not None else Response(status_code=204)


# ───────────────────────────── 智能体编辑页的摘要


@router.get("/agents/{agent_id}/credential-summary", response_model=CredentialSummaryOut)
async def credential_summary(
    agent_id: UUID, w: WiringDep, principal: PrincipalDep
) -> CredentialSummaryOut:
    """看得到这个智能体就能看摘要；能不能去设置看是不是所有者。"""
    agent = await _agent(w.session, agent_id)
    level = await w.agents.require(principal, agent)
    if not agent.acts_as_itself or agent.digital_employee_uid is None:
        return CredentialSummaryOut(acts_as_itself=agent.acts_as_itself)
    who = CredentialOwner.employee(agent)
    count = (await CredentialRepository(w.session).count_of([who]))[who]
    return CredentialSummaryOut(
        acts_as_itself=True,
        count=count,
        use_shared=await w.store.use_shared(who),
        can_manage=LEVEL_RANK[level] >= LEVEL_RANK["OWNER"],
        owner_ref=_ref(who),
    )
