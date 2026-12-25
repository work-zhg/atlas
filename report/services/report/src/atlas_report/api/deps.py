from __future__ import annotations

from typing import Annotated

from atlas_tenancy import TenantScope
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import AccessControl, Caller
from ..db.session import get_session
from ..wiring import Report

__all__ = ["CallerDep", "ManagerDep", "ReportDep", "SessionDep"]

SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]


def _report(request: Request) -> Report:
    return request.app.state.report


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
