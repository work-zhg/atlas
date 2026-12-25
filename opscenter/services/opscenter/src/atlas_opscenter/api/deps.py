from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import AUDIT_OP, AccessPolicy, Level, ModuleCatalog, OpsPrincipal, PrincipalResolver
from ..db.session import get_session
from ..gateway import OpsClient
from ..settings import OpsSettings, get_settings

__all__ = [
    "AuditorDep",
    "CatalogDep",
    "ClientDep",
    "PrincipalDep",
    "SessionDep",
    "SettingsDep",
    "TenantOwnerDep",
    "TenantReadDep",
    "TenantWriteDep",
]

SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]
SettingsDep = Annotated[OpsSettings, Depends(get_settings)]


def _client(request: Request) -> OpsClient:
    return request.app.state.ops_client


def _catalog(request: Request) -> ModuleCatalog:
    return request.app.state.modules


ClientDep = Annotated[OpsClient, Depends(_client)]
CatalogDep = Annotated[ModuleCatalog, Depends(_catalog)]


async def current_principal(request: Request) -> OpsPrincipal:
    resolver: PrincipalResolver = request.app.state.resolver
    return await resolver.resolve(request.headers)


PrincipalDep = Annotated[OpsPrincipal, Depends(current_principal)]


def _tenant_module(need: Level):
    async def dep(p: PrincipalDep, catalog: CatalogDep) -> OpsPrincipal:
        AccessPolicy.require(p, catalog.tenant(), need)
        return p

    return Depends(dep)


TenantReadDep = Annotated[OpsPrincipal, _tenant_module(Level.READ)]
TenantWriteDep = Annotated[OpsPrincipal, _tenant_module(Level.WRITE)]
TenantOwnerDep = Annotated[OpsPrincipal, _tenant_module(Level.OWNER)]


async def current_auditor(p: PrincipalDep) -> OpsPrincipal:
    AccessPolicy.require_op(p, AUDIT_OP)
    return p


AuditorDep = Annotated[OpsPrincipal, Depends(current_auditor)]
