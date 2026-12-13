"""接口依赖：数据库会话、组合根、调用身份。

管理接口和取数接口都经 API 网关来（/report/v1/… 去掉前缀后是 /v1/…）：网关验过登录，写好 X-Uid、
X-Tenant-Id；第二期 MCP 网关调同一套接口，X-Auth-Uid 写提问的人。身份与权限先拿授权快照核对企业，
再进入这个企业：之后的读写按它自动过滤。
"""

from __future__ import annotations

from typing import Annotated

from atlas_tenancy import TenantScope
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import AccessControl, Caller
from ..db.session import get_session
from ..wiring import Report

__all__ = ["CallerDep", "ManagerDep", "ReportDep", "SessionDep"]

#: scope="function"：请求事务在响应发出之前提交（不然前端拿到 200 时库里可能还没写）
SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]


def _report(request: Request) -> Report:
    return request.app.state.report  # type: ignore[no-any-return]


ReportDep = Annotated[Report, Depends(_report)]


async def caller(request: Request, rp: ReportDep) -> Caller:
    c = await rp.access.caller(request.headers)
    TenantScope.bind(c.tenant_uuid)
    return c


CallerDep = Annotated[Caller, Depends(caller)]


async def manager(c: CallerDep) -> Caller:
    AccessControl.require_manager(c)
    return c


ManagerDep = Annotated[Caller, Depends(manager)]
