"""管理接口 /v1（经 API 网关 /coderepo/v1，网关写 X-Uid、X-Tenant-Id）。

先判实例级别或项目管理权，再调领域。

GET    /v1/me                                         我是谁、能不能接入新实例
GET    /v1/directory?q=                               选人（本租户的人和数字员工）
GET    /v1/instances                                  实例切换器：全部实例和我的级别
POST   /v1/instances/test                             接入前测试连接          「全部实例」读写
POST   /v1/instances                                  接入                   「全部实例」读写
GET    /v1/instances/{i}                              实例详情
PATCH  /v1/instances/{i}                              改设置                 Owner
PUT    /v1/instances/{i}/credential                   换令牌                 Owner
POST   /v1/instances/{i}/test                         测试连接               只读
DELETE /v1/instances/{i}                              断开                   Owner

GET    /v1/instances/{i}/projects?kind=&q=&page=      项目、群组（非实例管理员：我能管成员的）
GET    /v1/instances/{i}/{projects|groups}/{p}/members           成员和来源
POST   /v1/instances/{i}/{projects|groups}/{p}/members           加人（没账号的先建）
PATCH  /v1/instances/{i}/{projects|groups}/{p}/members/{实例用户}  改角色、到期
DELETE /v1/instances/{i}/{projects|groups}/{p}/members/{实例用户}  移除
                                                  ↑ 实例读写，或在项目上能管成员

GET    /v1/instances/{i}/members                      平台成员和他在这个实例的账号（分页） 只读
GET    /v1/instances/{i}/members/{uid}                账号（现取）、公钥（现取）      只读
POST   /v1/instances/{i}/members/{uid}/account        创建账号                       读写
POST   /v1/instances/{i}/members/{uid}/account/link   关联已有账号                    读写
POST   /v1/instances/{i}/members/{uid}/account/invite 邀请（GitHub）                 读写
DELETE /v1/instances/{i}/members/{uid}/account        解除关联（实例上不动）           读写
POST   /v1/instances/{i}/members/{uid}/account/block  停用（写到实例）               读写
POST   /v1/instances/{i}/members/{uid}/keys           添加公钥                       读写
DELETE /v1/instances/{i}/members/{uid}/keys/{k}       删除公钥                       读写
GET    /v1/instances/{i}/candidates                   邮箱一致的候选（现算）          只读
POST   /v1/instances/{i}/candidates/confirm           确认（可批量）                  读写
POST   /v1/instances/{i}/candidates/reject            否认                           读写
GET    /v1/instances/{i}/unmatched                    对不上的账号（现算）            只读
POST   /v1/instances/{i}/unmatched/{实例用户}/link     关联到成员                     读写
POST   /v1/instances/{i}/unmatched/{实例用户}/block    停用                          读写
POST   /v1/members/{uid}/offboard                     离职处理：逐个实例停用（有读写的实例）
"""

from __future__ import annotations

import logging
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response

from ..access import Actor, InstanceLevel, Member, MemberKind
from ..access.control import AccessControl
from ..accounts import LinkState
from ..errors import CodeRepoError, NotFound
from ..grants import ActorRef
from ..instances import Capability, ConnectSpec, Instance, InstancePatch, ProjectKind, ProjectRef
from ..keys import KeyService
from ..wiring import CodeRepo
from .deps import AdminActorDep, CodeRepoDep, SessionDep
from .schemas import (
    AccountOut,
    AddKeyIn,
    AddMembersIn,
    AddResultOut,
    BlockResultOut,
    CandidateOut,
    ChangeMemberIn,
    ConfirmIn,
    ConnectIn,
    CreateAccountIn,
    CredentialIn,
    DirectoryPageOut,
    DirectoryRowOut,
    GroupRefOut,
    HostInfoOut,
    InstanceOut,
    InviteIn,
    KeyOut,
    LinkIn,
    LinkSubjectIn,
    MemberDetailOut,
    MemberRowOut,
    MembersOut,
    MeOut,
    PairIn,
    PatchIn,
    ProjectDetailOut,
    ProjectOut,
    ProjectsOut,
    RemoteUserOut,
    RoleOut,
    SubjectOut,
    TestIn,
    UnmatchedPageOut,
    member_row,
    subject_out,
    subjects_out,
)

__all__ = ["router"]

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/v1", tags=["admin"])

require = AccessControl.require
require_all = AccessControl.require_all


async def _instance(cr: CodeRepo, session: SessionDep, instance_uuid: UUID) -> Instance:
    return await cr.registry(session).get(instance_uuid)


# ───────────────────────────── 我、选人


@router.get("/me", response_model=MeOut)
async def me(actor: AdminActorDep) -> MeOut:
    return MeOut(
        uid=actor.uid,
        name=actor.name,
        all_level=actor.all_level.name,
        can_connect=actor.all_level >= InstanceLevel.WRITE,
    )


@router.get("/directory", response_model=list[SubjectOut])
async def directory(
    actor: AdminActorDep, cr: CodeRepoDep, q: str | None = None, kind: MemberKind | None = None
) -> list[SubjectOut]:
    members = await cr.directory.members()
    if kind is not None:
        members = [m for m in members if m.kind is kind]
    if q:
        want = q.strip().lower()
        members = [
            m
            for m in members
            if want in m.name.lower()
            or want in m.account.lower()
            or want in (m.email or "").lower()
        ]
    members.sort(key=lambda m: (m.kind is MemberKind.DIGITAL, m.name))
    return list((await subjects_out(members[:200], cr.directory)).values())


# ───────────────────────────── 实例


@router.get("/instances", response_model=list[InstanceOut])
async def instances(
    actor: AdminActorDep, cr: CodeRepoDep, session: SessionDep
) -> list[InstanceOut]:
    """全部实例都列（只有名字、类型、连接状态）：项目维护者没有实例权限，也要先选实例再找他的项目。"""
    return [InstanceOut.of(i, actor) for i in await cr.registry(session).list()]


def _spec(body: TestIn) -> ConnectSpec:
    extra = body.model_dump(
        exclude={"kind", "base_url", "secret", "github_app_id", "github_installation_id"}
    )
    return ConnectSpec(
        kind=body.kind,
        base_url=body.base_url,
        secret=body.secret.get_secret_value(),
        github_app_id=body.github_app_id,
        github_installation_id=body.github_installation_id,
        **extra,
    )


@router.post("/instances/test", response_model=HostInfoOut)
async def test_new(
    body: TestIn, actor: AdminActorDep, cr: CodeRepoDep, session: SessionDep
) -> HostInfoOut:
    require_all(actor, InstanceLevel.WRITE, what="接入实例")
    return HostInfoOut.of(await cr.registry(session).test_spec(_spec(body)))


@router.post("/instances", response_model=InstanceOut, status_code=201)
async def connect(
    body: ConnectIn, actor: AdminActorDep, cr: CodeRepoDep, session: SessionDep
) -> InstanceOut:
    require_all(actor, InstanceLevel.WRITE, what="接入实例")
    inst = await cr.registry(session).connect(_spec(body), actor.uid)
    # 登记成用户中心的数据对象、接入的人是 Owner：之后才能按单个实例授权。
    # 失败就整个不接入（请求回滚）
    await cr.uc.register_instance(actor.uid, actor.tenant_uuid, inst.instance_uuid, inst.name)
    cr.access.forget(actor.uid, actor.tenant_uuid)
    refreshed = await cr.access.actor(
        {"x-uid": actor.uid, "x-tenant-id": str(actor.tenant_uuid)}, via=actor.via, require_app=True
    )
    return InstanceOut.of(inst, refreshed)


@router.get("/instances/{instance_uuid}", response_model=InstanceOut)
async def get_instance(
    instance_uuid: UUID, actor: AdminActorDep, cr: CodeRepoDep, session: SessionDep
) -> InstanceOut:
    return InstanceOut.of(await _instance(cr, session, instance_uuid), actor)


@router.patch("/instances/{instance_uuid}", response_model=InstanceOut)
async def patch_instance(
    instance_uuid: UUID, body: PatchIn, actor: AdminActorDep, cr: CodeRepoDep, session: SessionDep
) -> InstanceOut:
    require(actor, instance_uuid, InstanceLevel.OWNER, what="改实例设置")
    registry = cr.registry(session)
    inst = await registry.get(instance_uuid)
    renamed = body.name is not None and body.name.strip() != inst.name
    await registry.update(inst, InstancePatch(**body.model_dump()))
    if renamed:
        await cr.uc.rename_instance(actor.tenant_uuid, inst.instance_uuid, inst.name)
    return InstanceOut.of(inst, actor)


@router.put("/instances/{instance_uuid}/credential", response_model=HostInfoOut)
async def replace_credential(
    instance_uuid: UUID,
    body: CredentialIn,
    actor: AdminActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> HostInfoOut:
    require(actor, instance_uuid, InstanceLevel.OWNER, what="换令牌")
    registry = cr.registry(session)
    inst = await registry.get(instance_uuid)
    info = await registry.replace_credential(
        inst, body.secret.get_secret_value(), github_installation_id=body.github_installation_id
    )
    return HostInfoOut.of(info)


@router.post("/instances/{instance_uuid}/test", response_model=HostInfoOut)
async def test_instance(
    instance_uuid: UUID, actor: AdminActorDep, cr: CodeRepoDep, session: SessionDep
) -> HostInfoOut:
    require(actor, instance_uuid, InstanceLevel.READ, what="测试连接")
    registry = cr.registry(session)
    return HostInfoOut.of(await registry.test(await registry.get(instance_uuid)))


@router.delete("/instances/{instance_uuid}", status_code=204)
async def disconnect(
    instance_uuid: UUID, actor: AdminActorDep, cr: CodeRepoDep, session: SessionDep
) -> Response:
    require(actor, instance_uuid, InstanceLevel.OWNER, what="断开实例")
    registry = cr.registry(session)
    await registry.disconnect(await registry.get(instance_uuid))
    await session.commit()
    await cr.uc.drop_instance(actor.tenant_uuid, instance_uuid)
    return Response(status_code=204)


# ───────────────────────────── 项目


@router.get("/instances/{instance_uuid}/projects", response_model=ProjectsOut)
async def projects(
    instance_uuid: UUID,
    actor: AdminActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
    kind: ProjectKind = ProjectKind.PROJECT,
    q: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1, le=1000),
) -> ProjectsOut:
    inst = await _instance(cr, session, instance_uuid)
    result = await cr.grants(session).projects(
        inst, ActorRef(actor.uid, actor.level(instance_uuid)), kind, q or None, page
    )
    return ProjectsOut(
        items=[ProjectOut.of(p) for p in result.items],
        page=page,
        has_more=result.has_more,
        filtered=result.filtered,
        notice=result.notice,
    )


_KIND = {"projects": ProjectKind.PROJECT, "groups": ProjectKind.GROUP}


@router.get("/instances/{instance_uuid}/{kind}/{project_id}/members", response_model=MembersOut)
async def project_members(
    instance_uuid: UUID,
    kind: Literal["projects", "groups"],
    project_id: str,
    actor: AdminActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> MembersOut:
    inst = await _instance(cr, session, instance_uuid)
    grants = cr.grants(session)
    page = await grants.members(
        inst, ProjectRef(_KIND[kind], project_id), ActorRef(actor.uid, actor.level(instance_uuid))
    )
    # 库里唯一和实例有关的数据：这些实例用户各是平台上的谁
    owner_of = {
        a.remote_user_id: a.subject_uid for a in await grants.accounts.of_instance(instance_uuid)
    }
    people = await cr.directory.many(
        owner_of[v.remote_user_id] for v in page.members if v.remote_user_id in owner_of
    )
    subjects = await subjects_out(people.values(), cr.directory)
    matched: list[MemberRowOut] = []
    unmatched: list[MemberRowOut] = []
    for v in page.members:
        subject = subjects.get(owner_of.get(v.remote_user_id, ""))
        (matched if subject else unmatched).append(member_row(v, subject))
    p = page.project
    return MembersOut(
        project=ProjectDetailOut(
            **ProjectOut.of(p).model_dump(),
            ancestors=[GroupRefOut(path=g.path) for g in p.ancestors],
            shares=[GroupRefOut(path=s.path, max_role=s.max_role) for s in p.shares],
        ),
        members=matched,
        unmatched=unmatched,
        can_manage=page.decision.can_manage and inst.writable(),
        max_role=page.decision.max_role,
        my_role=page.decision.my_role,
        roles=[RoleOut.of(r) for r in page.roles.roles],
        manage_role=page.roles.manage,
    )


@router.post(
    "/instances/{instance_uuid}/{kind}/{project_id}/members", response_model=list[AddResultOut]
)
async def add_members(
    instance_uuid: UUID,
    kind: Literal["projects", "groups"],
    project_id: str,
    body: AddMembersIn,
    actor: AdminActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> list[AddResultOut]:
    inst = await _instance(cr, session, instance_uuid)
    results = await cr.grants(session).add(
        inst,
        ProjectRef(_KIND[kind], project_id),
        body.subjects,
        body.role,
        body.expires_on,
        ActorRef(actor.uid, actor.level(instance_uuid)),
    )
    return [
        AddResultOut(
            subject_uid=r.subject_uid, username=r.username, created_account=r.created_account
        )
        for r in results
    ]


@router.patch(
    "/instances/{instance_uuid}/{kind}/{project_id}/members/{remote_user_id}", status_code=204
)
async def change_member(
    instance_uuid: UUID,
    kind: Literal["projects", "groups"],
    project_id: str,
    remote_user_id: str,
    body: ChangeMemberIn,
    actor: AdminActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> Response:
    inst = await _instance(cr, session, instance_uuid)
    await cr.grants(session).change(
        inst,
        ProjectRef(_KIND[kind], project_id),
        remote_user_id,
        body.role,
        body.expires_on,
        ActorRef(actor.uid, actor.level(instance_uuid)),
    )
    return Response(status_code=204)


@router.delete(
    "/instances/{instance_uuid}/{kind}/{project_id}/members/{remote_user_id}", status_code=204
)
async def remove_member(
    instance_uuid: UUID,
    kind: Literal["projects", "groups"],
    project_id: str,
    remote_user_id: str,
    actor: AdminActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> Response:
    inst = await _instance(cr, session, instance_uuid)
    await cr.grants(session).remove(
        inst,
        ProjectRef(_KIND[kind], project_id),
        remote_user_id,
        ActorRef(actor.uid, actor.level(instance_uuid)),
    )
    return Response(status_code=204)


# ───────────────────────────── 成员与账号


@router.get("/instances/{instance_uuid}/members", response_model=DirectoryPageOut)
async def members(
    instance_uuid: UUID,
    actor: AdminActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
    q: str | None = None,
    kind: MemberKind | None = None,
    without_account: bool = False,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
) -> DirectoryPageOut:
    """用户中心里的人和数字员工，以及他们在这个实例上的账号（只查库，不调实例）。分页。

    成员目录按租户缓存着（见 MemberDirectory），筛选、分页在内存里做。
    """
    require(actor, instance_uuid, InstanceLevel.READ, what="看成员")
    await _instance(cr, session, instance_uuid)
    accounts = {a.subject_uid: a for a in await cr.accounts(session).of_instance(instance_uuid)}
    people = {m.uid: m for m in await cr.directory.members()}
    # 关联过账号、后来离职（用户中心停用）的人也列出来：离职处理从这里点
    people |= await cr.directory.many(accounts.keys() - people.keys())
    rows = list(people.values())

    def missing(m: Member) -> bool:
        acc = accounts.get(m.uid)
        return acc is None or acc.link_state is not LinkState.LINKED

    gap = sum(1 for m in rows if missing(m))
    if without_account:
        rows = [m for m in rows if missing(m)]
    if kind is not None:
        rows = [m for m in rows if m.kind is kind]
    if q:
        want = q.strip().lower()
        rows = [
            m
            for m in rows
            if want in m.name.lower()
            or want in m.account.lower()
            or want in (m.email or "").lower()
        ]
    rows.sort(key=lambda m: (m.kind is MemberKind.DIGITAL, not m.active, m.name))
    shown = rows[(page - 1) * size : page * size]
    subjects = await subjects_out(shown, cr.directory)
    return DirectoryPageOut(
        items=[
            DirectoryRowOut(
                subject=subjects[m.uid],
                account=AccountOut.of(accounts[m.uid]) if m.uid in accounts else None,
            )
            for m in shown
        ],
        total=len(rows),
        without_account=gap,
    )


@router.get("/instances/{instance_uuid}/members/{uid}", response_model=MemberDetailOut)
async def member_detail(
    instance_uuid: UUID, uid: str, actor: AdminActorDep, cr: CodeRepoDep, session: SessionDep
) -> MemberDetailOut:
    require(actor, instance_uuid, InstanceLevel.READ, what="看成员")
    accounts = cr.accounts(session)
    inst = await accounts.registry.get(instance_uuid)
    m = await cr.directory.member(uid)
    if m is None:
        raise NotFound("SUBJECT_NOT_FOUND", "用户中心里没有这个成员")
    out = MemberDetailOut(subject=await subject_out(m, cr.directory))
    acc = await accounts.account_of(instance_uuid, uid)
    if acc is not None:
        acc = await accounts.refresh_invite(inst, acc)
    if acc is None:
        return out
    out.account = AccountOut.of(acc)
    try:
        host = await accounts.registry.host(inst)
        remote = await host.user(acc.remote_user_id)
        out.remote = RemoteUserOut.of(remote) if remote else None
        if remote is None:
            out.error = f"{inst.name} 上已经没有 @{acc.username} 这个账号了"
        elif inst.can(Capability.MANAGE_KEYS) and acc.link_state is LinkState.LINKED:
            out.keys = [
                KeyOut.of(k) for k in await KeyService(accounts.registry, accounts).list(inst, uid)
            ]
    except CodeRepoError as exc:
        out.error = exc.message
    return out


async def _write_instance(
    cr: CodeRepo, session: SessionDep, actor: Actor, instance_uuid: UUID, what: str
) -> Instance:
    require(actor, instance_uuid, InstanceLevel.WRITE, what=what)
    return await _instance(cr, session, instance_uuid)


@router.post(
    "/instances/{instance_uuid}/members/{uid}/account", response_model=AccountOut, status_code=201
)
async def create_account(
    instance_uuid: UUID,
    uid: str,
    body: CreateAccountIn,
    actor: AdminActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> AccountOut:
    inst = await _write_instance(cr, session, actor, instance_uuid, "创建账号")
    acc = await cr.accounts(session).create(inst, uid, actor.uid, body.username or None)
    return AccountOut.of(acc)


@router.post("/instances/{instance_uuid}/members/{uid}/account/link", response_model=AccountOut)
async def link_account(
    instance_uuid: UUID,
    uid: str,
    body: LinkIn,
    actor: AdminActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> AccountOut:
    inst = await _write_instance(cr, session, actor, instance_uuid, "关联账号")
    return AccountOut.of(await cr.accounts(session).link(inst, uid, body.remote_user_id, actor.uid))


@router.post("/instances/{instance_uuid}/members/{uid}/account/invite", response_model=AccountOut)
async def invite_account(
    instance_uuid: UUID,
    uid: str,
    body: InviteIn,
    actor: AdminActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> AccountOut:
    inst = await _write_instance(cr, session, actor, instance_uuid, "邀请")
    return AccountOut.of(await cr.accounts(session).invite(inst, uid, body.username, actor.uid))


@router.delete("/instances/{instance_uuid}/members/{uid}/account", status_code=204)
async def unlink_account(
    instance_uuid: UUID, uid: str, actor: AdminActorDep, cr: CodeRepoDep, session: SessionDep
) -> Response:
    await _write_instance(cr, session, actor, instance_uuid, "解除关联")
    accounts = cr.accounts(session)
    acc = await accounts.account_of(instance_uuid, uid)
    if acc is not None:
        await accounts.unlink(acc)
    return Response(status_code=204)


@router.post("/instances/{instance_uuid}/members/{uid}/account/block", status_code=204)
async def block_account(
    instance_uuid: UUID, uid: str, actor: AdminActorDep, cr: CodeRepoDep, session: SessionDep
) -> Response:
    inst = await _write_instance(cr, session, actor, instance_uuid, "停用账号")
    accounts = cr.accounts(session)
    acc = await accounts.account_of(instance_uuid, uid)
    if acc is None:
        raise NotFound("ACCOUNT_NOT_FOUND", "他在这个实例上没有账号")
    await accounts.block(inst, acc.remote_user_id)
    return Response(status_code=204)


@router.post(
    "/instances/{instance_uuid}/members/{uid}/keys", response_model=KeyOut, status_code=201
)
async def add_key(
    instance_uuid: UUID,
    uid: str,
    body: AddKeyIn,
    actor: AdminActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> KeyOut:
    inst = await _write_instance(cr, session, actor, instance_uuid, "添加公钥")
    return KeyOut.of(await cr.keys(session).add(inst, uid, body.public_key, body.title))


@router.delete("/instances/{instance_uuid}/members/{uid}/keys/{key_id}", status_code=204)
async def remove_key(
    instance_uuid: UUID,
    uid: str,
    key_id: str,
    actor: AdminActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> Response:
    inst = await _write_instance(cr, session, actor, instance_uuid, "删除公钥")
    await cr.keys(session).remove(inst, uid, key_id)
    return Response(status_code=204)


# ───────────────────────────── 邮箱候选、对不上的账号


@router.get("/instances/{instance_uuid}/candidates", response_model=list[CandidateOut])
async def candidates(
    instance_uuid: UUID, actor: AdminActorDep, cr: CodeRepoDep, session: SessionDep
) -> list[CandidateOut]:
    require(actor, instance_uuid, InstanceLevel.READ, what="看邮箱匹配")
    accounts = cr.accounts(session)
    inst = await accounts.registry.get(instance_uuid)
    pairs = await accounts.candidates(inst)
    subjects = await subjects_out((m for _, m in pairs), cr.directory)
    return [CandidateOut(remote=RemoteUserOut.of(u), subject=subjects[m.uid]) for u, m in pairs]


@router.post("/instances/{instance_uuid}/candidates/confirm", response_model=list[AccountOut])
async def confirm(
    instance_uuid: UUID, body: ConfirmIn, actor: AdminActorDep, cr: CodeRepoDep, session: SessionDep
) -> list[AccountOut]:
    inst = await _write_instance(cr, session, actor, instance_uuid, "确认邮箱匹配")
    created = await cr.accounts(session).confirm(
        inst, [(p.remote_user_id, p.subject_uid) for p in body.pairs], actor.uid
    )
    return [AccountOut.of(a) for a in created]


@router.post("/instances/{instance_uuid}/candidates/reject", status_code=204)
async def reject(
    instance_uuid: UUID, body: PairIn, actor: AdminActorDep, cr: CodeRepoDep, session: SessionDep
) -> Response:
    inst = await _write_instance(cr, session, actor, instance_uuid, "否认邮箱匹配")
    await cr.accounts(session).reject(inst, body.remote_user_id, body.subject_uid, actor.uid)
    return Response(status_code=204)


@router.get("/instances/{instance_uuid}/unmatched", response_model=UnmatchedPageOut)
async def unmatched(
    instance_uuid: UUID,
    actor: AdminActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100, description="用户名或邮箱里有这几个字")] = None,
    cursor: Annotated[int, Query(ge=1, description="上一页的 next_cursor")] = 1,
) -> UnmatchedPageOut:
    require(actor, instance_uuid, InstanceLevel.READ, what="看对不上的账号")
    accounts = cr.accounts(session)
    inst = await accounts.registry.get(instance_uuid)
    found = await accounts.unmatched(inst, q=(q or "").strip() or None, page=cursor)
    return UnmatchedPageOut(
        items=[RemoteUserOut.of(u) for u in found.items], next_cursor=found.next_page
    )


@router.post(
    "/instances/{instance_uuid}/unmatched/{remote_user_id}/link", response_model=AccountOut
)
async def link_unmatched(
    instance_uuid: UUID,
    remote_user_id: str,
    body: LinkSubjectIn,
    actor: AdminActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> AccountOut:
    inst = await _write_instance(cr, session, actor, instance_uuid, "关联账号")
    return AccountOut.of(
        await cr.accounts(session).link(inst, body.subject_uid, remote_user_id, actor.uid)
    )


@router.post("/instances/{instance_uuid}/unmatched/{remote_user_id}/block", status_code=204)
async def block_unmatched(
    instance_uuid: UUID,
    remote_user_id: str,
    actor: AdminActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> Response:
    inst = await _write_instance(cr, session, actor, instance_uuid, "停用账号")
    await cr.accounts(session).block(inst, remote_user_id)
    return Response(status_code=204)


# ───────────────────────────── 离职


@router.post("/members/{uid}/offboard", response_model=list[BlockResultOut])
async def offboard(
    uid: str, actor: AdminActorDep, cr: CodeRepoDep, session: SessionDep
) -> list[BlockResultOut]:
    """按对应关系找出他在每台实例上的账号逐个停用；只停我有读写的实例，其余如实标「跳过」。"""
    results = await cr.accounts(session).block_all(
        uid, lambda inst: actor.level(inst.instance_uuid) >= InstanceLevel.WRITE
    )
    logger.info(
        "%s 为 %s 做离职处理：%s", actor.uid, uid, [(r.instance_name, r.outcome) for r in results]
    )
    return [
        BlockResultOut(
            instance_uuid=r.instance_uuid,
            instance_name=r.instance_name,
            username=r.username,
            outcome=r.outcome,  # type: ignore[arg-type]
            reason=r.reason,
        )
        for r in results
    ]
