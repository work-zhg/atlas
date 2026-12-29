from __future__ import annotations

import logging
from uuid import UUID

from fastapi import APIRouter, Query, Response

from ..access import Basis, Level
from ..accounts import LinkState
from ..errors import CodeRepoError, Forbidden
from ..instances import Capability, Instance
from ..platform import Subject, Tenant
from .deps import AgentPlatformDep, CodeRepoDep, InternalActorDep, SessionDep, UserCenterDep
from .schemas import (
    GitAccountOut,
    GitAccountsIn,
    GitTokenOut,
    InternalAccountOut,
    InternalAddKeyIn,
    InternalCreateAccountIn,
    InternalInstanceOut,
    InternalKeyOut,
)

__all__ = ["router"]

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal/v1", tags=["internal"])


def _instance_out(i: Instance) -> InternalInstanceOut:
    return InternalInstanceOut(
        instance_id=i.instance_uuid,
        name=i.name,
        kind=i.kind,
        base_url=i.base_url,
        ssh_endpoint=i.ssh_endpoint,
        can_create=i.can(Capability.CREATE_USER),
        can_manage_keys=i.can(Capability.MANAGE_KEYS),
        healthy=i.writable(),
    )


@router.get("/instances", response_model=list[InternalInstanceOut])
async def instances(
    actor: InternalActorDep, cr: CodeRepoDep, session: SessionDep
) -> list[InternalInstanceOut]:
    return [_instance_out(i) for i in await cr.registry(session).list()]


@router.get("/subjects/{uid}/accounts", response_model=list[InternalAccountOut])
async def accounts_of(
    uid: str, actor: InternalActorDep, cr: CodeRepoDep, session: SessionDep
) -> list[InternalAccountOut]:
    """账号以本系统为准，Agent 平台每次现问、不存。是不是外部用户从实例现取（连不上时为空）。"""
    basis = await cr.guard().basis(actor, uid)
    service = cr.accounts(session)
    out: list[InternalAccountOut] = []
    accounts = await service.accounts_of(uid)
    instances = await service.registry.repo.many({a.instance_uuid for a in accounts})
    # 逐个：每个账号在不同的实例上，各自现取
    for acc in accounts:
        inst = instances.get(acc.instance_uuid)
        if inst is None:
            continue
        if basis is None and actor.level(inst.instance_uuid) < Level.WRITE:
            continue
        refreshed = await service.refresh_invite(inst, acc)
        if refreshed is None:
            continue
        external: bool | None = None
        try:
            remote = await (await service.registry.host(inst)).user(refreshed.remote_user_id)
            external = remote.external if remote else None
        except CodeRepoError:
            pass
        out.append(
            InternalAccountOut(
                account_uuid=refreshed.account_uuid,
                instance_id=inst.instance_uuid,
                instance_name=inst.name,
                username=refreshed.username,
                state=LinkState(refreshed.state),
                created_by_platform=refreshed.created_by_platform,
                external=external,
            )
        )
    if basis is None and not out:
        raise Forbidden(
            "SUBJECT_FORBIDDEN",
            "你不能查这个成员的账号：只能是本人、数字员工的所有者，或者对实例有读写权限",
        )
    return out


@router.post("/subjects/{uid}/accounts", response_model=InternalAccountOut, status_code=201)
async def create_account(
    uid: str,
    body: InternalCreateAccountIn,
    actor: InternalActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> InternalAccountOut:
    basis = await cr.guard().may_act_for(actor, uid, body.instance_id)
    if basis is Basis.SELF:
        raise Forbidden(
            "SELF_CREATE_FORBIDDEN", "人的代码仓库账号要找代码仓库管理员创建（或关联已有账号）"
        )
    service = cr.accounts(session)
    inst = await service.registry.get(body.instance_id)
    acc = await service.create(inst, uid, actor.uid, body.username or None)
    logger.info(
        "Agent 平台为 %s 建账号 @%s（操作人 %s，依据 %s）",
        uid,
        acc.username,
        actor.uid,
        basis.value,
    )
    member = await cr.directory.member(uid)
    return InternalAccountOut(
        account_uuid=acc.account_uuid,
        instance_id=inst.instance_uuid,
        instance_name=inst.name,
        username=acc.username,
        state=LinkState(acc.state),
        created_by_platform=True,
        external=bool(member and member.is_digital),
    )


@router.post("/subjects/{uid}/keys", response_model=InternalKeyOut, status_code=201)
async def add_key(
    uid: str, body: InternalAddKeyIn, actor: InternalActorDep, cr: CodeRepoDep, session: SessionDep
) -> InternalKeyOut:
    await cr.guard().may_act_for(actor, uid, body.instance_id)
    keys = cr.keys(session)
    inst = await keys.registry.get(body.instance_id)
    key = await keys.add(inst, uid, body.public_key, body.title)
    return InternalKeyOut(remote_key_id=key.id, title=key.title, fingerprint=key.fingerprint)


@router.delete("/subjects/{uid}/keys/{remote_key_id}", status_code=204)
async def remove_key(
    uid: str,
    remote_key_id: str,
    actor: InternalActorDep,
    cr: CodeRepoDep,
    session: SessionDep,
    instance_id: UUID = Query(...),
) -> Response:
    await cr.guard().may_act_for(actor, uid, instance_id)
    keys = cr.keys(session)
    inst = await keys.registry.get(instance_id)
    await keys.remove(inst, uid, remote_key_id)
    return Response(status_code=204)


@router.post("/git-accounts/sync", response_model=list[GitAccountOut])
async def sync_git_accounts(
    body: GitAccountsIn, tenant: UserCenterDep, cr: CodeRepoDep, session: SessionDep
) -> list[GitAccountOut]:
    """用户中心新建、停用、重新启用用户以后调：在平台 Gitea 上开通、停用、恢复账号。

    可以重复调。一个用户没成不影响别的，各自的结果在返回里。
    """
    results = await cr.platform(session).sync(
        Tenant(body.tenant_code, body.tenant_name),
        [Subject(str(s.uid), s.account, s.name, s.active) for s in body.subjects],
    )
    return [GitAccountOut(uid=UUID(r.uid), outcome=r.outcome, reason=r.reason) for r in results]


@router.get("/subjects/{uid}/git-tokens", response_model=list[GitTokenOut])
async def git_tokens(
    uid: UUID, tenant: AgentPlatformDep, cr: CodeRepoDep, session: SessionDep, response: Response
) -> list[GitTokenOut]:
    """智能体每轮开始时，Agent 平台按身份（使用者本人或数字员工）取平台分配的令牌。

    只在 path_prefix 开头的地址上使用。还没开通、已停用时返回空列表。
    """
    response.headers["Cache-Control"] = "no-store"
    return [
        GitTokenOut(
            instance_id=t.instance_uuid,
            base_url=t.base_url,
            path_prefix=t.path_prefix,
            username=t.username,
            token=t.token.get_secret_value(),
        )
        for t in await cr.platform(session).tokens_of(str(uid))
    ]
