from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query

from ..access.service_scope import Member, MemberKind
from .deps import (
    AuthzDep,
    BoardDep,
    CatalogDep,
    KeysDep,
    OperatorDep,
    ScopesDep,
    SessionDep,
    verified_tenant,
)
from .schemas import AgentRefOut, EveryoneIn, MembersIn, OwnerIn, PersonOut, ScopeOut

AGENTS_SHOWN = 50

router = APIRouter(prefix="/api/v1", tags=["scope"], dependencies=[Depends(verified_tenant)])


@router.get("/services/{name}/scope", response_model=ScopeOut)
async def get_scope(name: str, board: BoardDep) -> ScopeOut:
    return await board.scope(name)


@router.put("/services/{name}/scope", response_model=ScopeOut)
async def set_everyone(
    name: str,
    body: EveryoneIn,
    operator: OperatorDep,
    catalog: CatalogDep,
    scopes: ScopesDep,
    board: BoardDep,
    session: SessionDep,
) -> ScopeOut:
    await scopes.set_everyone(await catalog.get(name), body.everyone, operator=operator)
    await session.commit()
    return await board.scope(name)


@router.put("/services/{name}/scope/members", response_model=ScopeOut)
async def put_members(
    name: str,
    body: MembersIn,
    operator: OperatorDep,
    catalog: CatalogDep,
    scopes: ScopesDep,
    board: BoardDep,
    session: SessionDep,
) -> ScopeOut:
    """添加智能体和成员，或者改他们能用的工具，立即生效。成员没有 API Key 也能添加。"""
    members = [
        Member(m.kind, m.id, m.name, None if m.tools is None else tuple(m.tools), m.holder_uid)
        for m in body.members
    ]
    await scopes.put(await catalog.get(name), members, operator=operator)
    await session.commit()
    return await board.scope(name)


@router.delete("/services/{name}/scope/members/{kind}/{member}", response_model=ScopeOut)
async def remove_member(
    name: str,
    kind: MemberKind,
    member: str,
    operator: OperatorDep,
    catalog: CatalogDep,
    scopes: ScopesDep,
    board: BoardDep,
    session: SessionDep,
) -> ScopeOut:
    await scopes.remove(await catalog.get(name), kind, member, operator=operator)
    await session.commit()
    return await board.scope(name)


@router.post("/services/{name}/owners", response_model=ScopeOut)
async def add_owner(
    name: str,
    body: OwnerIn,
    operator: OperatorDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    board: BoardDep,
    session: SessionDep,
) -> ScopeOut:
    svc = await catalog.live(name)
    operator = await authz.require_assign(operator, name)
    await authz.add_owner(svc, str(body.user_id), operator=operator.uid)
    await session.commit()
    return await board.scope(name)


@router.delete("/services/{name}/owners/{user_id}", response_model=ScopeOut)
async def remove_owner(
    name: str,
    user_id: UUID,
    operator: OperatorDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    board: BoardDep,
    session: SessionDep,
) -> ScopeOut:
    svc = await catalog.live(name)
    operator = await authz.require_assign(operator, name)
    await authz.remove_owner(svc, str(user_id), operator=operator.uid)
    await session.commit()
    return await board.scope(name)


@router.get("/agents")
async def search_agents(
    operator: OperatorDep,
    authz: AuthzDep,
    keys: KeysDep,
    q: str = Query(default="", max_length=50),
) -> list[AgentRefOut]:
    """可以添加进可用范围的智能体，自己看不到的也在里面。按名称排序，最多 50 个。"""
    await authz.require_grantor(operator)
    found = await keys.find_agents(q, limit=AGENTS_SHOWN)
    return [AgentRefOut(id=str(key.client_code), name=key.name) for key in found]


@router.get("/users")
async def search_users(
    operator: OperatorDep, authz: AuthzDep, q: str = Query(min_length=1, max_length=50)
) -> list[PersonOut]:
    await authz.require_grantor(operator)
    return [
        PersonOut(id=u["id"], name=u["name"], account=u["account"])
        for u in await authz.search_people(q)
    ]
