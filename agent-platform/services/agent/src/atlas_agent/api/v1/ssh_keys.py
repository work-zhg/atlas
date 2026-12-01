"""SSH 密钥（c4-model/agent/credentials/code-credentials-ssh-key.html · CredentialRoutes）。

    GET    /v1/me/ssh-keys                       我的（以人为权限的智能体在我的沙箱里用）
    POST   /v1/me/ssh-keys                       新建第二步：{name, host, port, confirmed}
    GET    /v1/me/ssh-keys/events                操作记录
    GET    /v1/agents/{id}/ssh-keys              这个智能体的数字员工的（编辑者能管）
    POST   /v1/agents/{id}/ssh-keys
    GET    /v1/agents/{id}/ssh-keys/events
    POST   /v1/ssh-keys/probe                    新建第一步：取主机公钥和指纹给用户核对（不落库）
    PATCH  /v1/ssh-keys/{id}                     停用 / 启用：{enabled}
    POST   /v1/ssh-keys/{id}/regenerate          换一对新的（返回新公钥，要去 GitLab 换）
    POST   /v1/ssh-keys/{id}/host                重新核对主机：{confirmed}
    DELETE /v1/ssh-keys/{id}                     删除（操作记录保留）

★ 看不到的密钥一律 404；人只管自己的，管理员也不能代管。没有私钥，也没有导入、下载。
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from ...auth.agent_access import AgentAccess
from ...auth.authz import PrincipalDep
from ...credentials.delivery import DeliveryLog
from ...credentials.ssh.service import OwnerAccess, SshKeyService
from ...credentials.ssh.values import CredentialOwner, HostKeys, SshEndpoint
from ...db.models import Agent, SshKey, SshKeyEvent
from ...db.session import SessionDep, fetch_one
from ...errors import Conflict, NotFound
from ...repositories.agent import AgentRepository
from ...schemas.ssh_key import (
    HostKeyOut,
    HostProbeIn,
    HostProbeOut,
    HostTrustIn,
    SshKeyCreateIn,
    SshKeyEventListOut,
    SshKeyEventOut,
    SshKeyListOut,
    SshKeyOut,
    SshKeyPatchIn,
)

router = APIRouter(tags=["ssh-keys"])


def _service(request: Request, session: SessionDep) -> SshKeyService:
    access = OwnerAccess(session, AgentAccess(request.app.state.uc))
    return SshKeyService(session, access=access)


ServiceDep = Annotated[SshKeyService, Depends(_service)]


def _host_keys(text: str | HostKeys) -> list[HostKeyOut]:
    keys = HostKeys.from_text(text) if isinstance(text, str) else text
    return [HostKeyOut(type=t, fingerprint=fp) for t, fp in keys.entries()]


async def _out(session: AsyncSession, keys: list[SshKey]) -> list[SshKeyOut]:
    last = await DeliveryLog(session).last_of([k.key_uuid for k in keys])
    return [
        SshKeyOut(
            id=k.key_uuid,
            name=k.name,
            host=k.host,
            port=k.port,
            public_key=k.public_key,
            fingerprint=k.fingerprint,
            enabled=k.enabled,
            version=k.version,
            host_keys=_host_keys(k.host_keys),
            created_at=k.created_at,
            updated_at=k.updated_at,
            last_delivered_at=last.get(k.key_uuid),
        )
        for k in keys
    ]


async def _one(session: AsyncSession, key: SshKey) -> SshKeyOut:
    await session.flush()
    await session.refresh(key)  # created_at / updated_at 是库里给的
    return (await _out(session, [key]))[0]


async def _events(session: AsyncSession, events: list[SshKeyEvent]) -> SshKeyEventListOut:
    names = await AgentRepository(session).owner_names([e.actor_uuid for e in events])
    return SshKeyEventListOut(
        data=[
            SshKeyEventOut(
                id=e.event_uuid,
                key_id=e.key_uuid,
                kind=e.kind,
                key_name=e.key_name,
                endpoint=e.endpoint,
                fingerprint=e.fingerprint,
                actor_id=e.actor_uuid,
                actor_name=names.get(e.actor_uuid, ""),
                at=e.created_at,
            )
            for e in events
        ]
    )


async def _employee(session: AsyncSession, agent_id: UUID) -> CredentialOwner:
    """智能体的数字员工。谁能管由 OwnerAccess 判（编辑权），这里只找主体。"""
    agent = await fetch_one(session, Agent, Agent.agent_uuid == agent_id)
    if agent is None:
        raise NotFound(f"智能体 {agent_id} 不存在", agent_id=str(agent_id))
    if agent.digital_employee_uid is None:
        raise Conflict("这个智能体还没有数字员工，配不了凭据：请联系管理员回填")
    return CredentialOwner.employee(agent)


# ───────────────────────────── 我的


@router.get("/me/ssh-keys", response_model=SshKeyListOut)
async def my_keys(
    session: SessionDep, service: ServiceDep, principal: PrincipalDep
) -> SshKeyListOut:
    keys = await service.list(principal, CredentialOwner.person(principal.uid))
    return SshKeyListOut(data=await _out(session, keys))


@router.post("/me/ssh-keys", response_model=SshKeyOut, status_code=status.HTTP_201_CREATED)
async def create_my_key(
    body: SshKeyCreateIn, session: SessionDep, service: ServiceDep, principal: PrincipalDep
) -> SshKeyOut:
    owner = CredentialOwner.person(principal.uid)
    key = await service.create(
        principal, owner, body.name, SshEndpoint.parse(body.host, body.port), body.confirmed
    )
    return await _one(session, key)


@router.get("/me/ssh-keys/events", response_model=SshKeyEventListOut)
async def my_events(
    session: SessionDep, service: ServiceDep, principal: PrincipalDep
) -> SshKeyEventListOut:
    events = await service.events(principal, CredentialOwner.person(principal.uid))
    return await _events(session, events)


# ───────────────────────────── 智能体的数字员工


@router.get("/agents/{agent_id}/ssh-keys", response_model=SshKeyListOut)
async def agent_keys(
    agent_id: UUID, session: SessionDep, service: ServiceDep, principal: PrincipalDep
) -> SshKeyListOut:
    keys = await service.list(principal, await _employee(session, agent_id))
    return SshKeyListOut(data=await _out(session, keys))


@router.post(
    "/agents/{agent_id}/ssh-keys", response_model=SshKeyOut, status_code=status.HTTP_201_CREATED
)
async def create_agent_key(
    agent_id: UUID,
    body: SshKeyCreateIn,
    session: SessionDep,
    service: ServiceDep,
    principal: PrincipalDep,
) -> SshKeyOut:
    owner = await _employee(session, agent_id)
    key = await service.create(
        principal, owner, body.name, SshEndpoint.parse(body.host, body.port), body.confirmed
    )
    return await _one(session, key)


@router.get("/agents/{agent_id}/ssh-keys/events", response_model=SshKeyEventListOut)
async def agent_events(
    agent_id: UUID, session: SessionDep, service: ServiceDep, principal: PrincipalDep
) -> SshKeyEventListOut:
    events = await service.events(principal, await _employee(session, agent_id))
    return await _events(session, events)


# ───────────────────────────── 按密钥


@router.post("/ssh-keys/probe", response_model=HostProbeOut)
async def probe_host(body: HostProbeIn, service: ServiceDep) -> HostProbeOut:
    endpoint = SshEndpoint.parse(body.host, body.port)
    keys = await service.probe_host(endpoint)
    return HostProbeOut(host=endpoint.host, port=endpoint.port, host_keys=_host_keys(keys))


@router.patch("/ssh-keys/{key_id}", response_model=SshKeyOut)
async def set_enabled(
    key_id: UUID,
    body: SshKeyPatchIn,
    session: SessionDep,
    service: ServiceDep,
    principal: PrincipalDep,
) -> SshKeyOut:
    return await _one(session, await service.set_enabled(principal, key_id, body.enabled))


@router.post("/ssh-keys/{key_id}/regenerate", response_model=SshKeyOut)
async def regenerate(
    key_id: UUID, session: SessionDep, service: ServiceDep, principal: PrincipalDep
) -> SshKeyOut:
    return await _one(session, await service.regenerate(principal, key_id))


@router.post("/ssh-keys/{key_id}/host", response_model=SshKeyOut)
async def reverify_host(
    key_id: UUID,
    body: HostTrustIn,
    session: SessionDep,
    service: ServiceDep,
    principal: PrincipalDep,
) -> SshKeyOut:
    return await _one(session, await service.reverify_host(principal, key_id, body.confirmed))


@router.delete("/ssh-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_key(key_id: UUID, service: ServiceDep, principal: PrincipalDep) -> Response:
    await service.delete(principal, key_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
