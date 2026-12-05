"""接口依赖：数据库会话、组合根、操作人。

    管理接口  /v1/*           人经 API 网关来：网关验过 JWT，写好 X-Uid、X-Tenant-Id；
                              要求能用「代码仓库」应用
    内部接口  /internal/v1/*  只收 X-Caller-App = atlas；X-Uid 写操作人；不要求操作人开通了代码仓库

两类都先认出操作人（用户中心核对「这个人在这个租户里」），再进入这个租户：之后的读写按它自动过滤。
"""

from __future__ import annotations

from typing import Annotated

from atlas_tenancy import TenantScope
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Actor, Via
from ..db.session import get_session
from ..wiring import CodeRepo

__all__ = ["AdminActorDep", "CodeRepoDep", "InternalActorDep", "SessionDep"]

#: scope="function"：请求事务在响应发出之前提交（不然前端拿到 200 时库里可能还没写）
SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]


def _repo(request: Request) -> CodeRepo:
    return request.app.state.coderepo  # type: ignore[no-any-return]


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
