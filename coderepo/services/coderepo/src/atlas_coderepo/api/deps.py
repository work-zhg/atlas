from __future__ import annotations

from typing import Annotated

from atlas_tenancy import TenantScope
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Actor, Via
from ..db.session import get_session
from ..wiring import CodeRepo

__all__ = ["AdminActorDep", "CodeRepoDep", "InternalActorDep", "SessionDep"]

SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]


def _repo(request: Request) -> CodeRepo:
    return request.app.state.coderepo


CodeRepoDep = Annotated[CodeRepo, Depends(_repo)]


async def admin_actor(request: Request, cr: CodeRepoDep) -> Actor:
    actor = await cr.access.actor(request.headers, via=Via.GATEWAY, require_app=True)
    TenantScope.bind(actor.tenant_uuid)
    return actor


async def internal_actor(request: Request, cr: CodeRepoDep) -> Actor:
    cr.access.require_internal_caller(request.headers)
    actor = await cr.access.actor(request.headers, via=Via.ATLAS, require_app=False)
    TenantScope.bind(actor.tenant_uuid)
    return actor


AdminActorDep = Annotated[Actor, Depends(admin_actor)]
InternalActorDep = Annotated[Actor, Depends(internal_actor)]
