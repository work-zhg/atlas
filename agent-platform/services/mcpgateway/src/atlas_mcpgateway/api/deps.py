from __future__ import annotations

from typing import Annotated
from uuid import UUID

from atlas_tenancy import TenantScope, parse_tenant
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .. import wiring
from ..access.authorization import Authorization, Operator
from ..access.holder import HolderCheck
from ..access.key_access import AccessCache
from ..access.service_scope import ServiceScopes
from ..access.usercenter import UserCenter
from ..catalog.service import ServiceCatalog
from ..db.session import get_session
from ..errors import Forbidden, Unauthorized
from ..i18n import t
from ..invocation.service import ToolInvocation
from ..keys.policy import ClientTypePolicy
from ..keys.service import ApiKeys
from ..onboarding.service import Onboarding
from ..settings import GatewaySettings, get_settings
from ..upstream.gateway import UpstreamGateway
from .board import ServiceBoard

__all__ = [
    "AuthzDep",
    "BoardDep",
    "CatalogDep",
    "HoldersDep",
    "InvocationDep",
    "KeysDep",
    "ManagerDep",
    "OnboardingDep",
    "OperatorDep",
    "PolicyDep",
    "ScopesDep",
    "SessionDep",
    "SettingsDep",
    "verified_tenant",
]

SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]
SettingsDep = Annotated[GatewaySettings, Depends(get_settings)]


def get_uc(request: Request) -> UserCenter:
    return request.app.state.uc


def get_cache(request: Request) -> AccessCache:
    return request.app.state.access


def get_upstream(request: Request) -> UpstreamGateway:
    return request.app.state.upstream


def get_invocation(request: Request) -> ToolInvocation:
    return request.app.state.invocation


UcDep = Annotated[UserCenter, Depends(get_uc)]
CacheDep = Annotated[AccessCache, Depends(get_cache)]
UpstreamDep = Annotated[UpstreamGateway, Depends(get_upstream)]
InvocationDep = Annotated[ToolInvocation, Depends(get_invocation)]


def get_catalog(session: SessionDep, uc: UcDep, upstream: UpstreamDep) -> ServiceCatalog:
    return wiring.catalog(session, uc, upstream)


def get_authz(session: SessionDep, uc: UcDep, cache: CacheDep) -> Authorization:
    return wiring.authorization(session, uc, cache)


def get_holders(uc: UcDep) -> HolderCheck:
    return HolderCheck(uc)


CatalogDep = Annotated[ServiceCatalog, Depends(get_catalog)]
HoldersDep = Annotated[HolderCheck, Depends(get_holders)]
AuthzDep = Annotated[Authorization, Depends(get_authz)]


def get_keys(session: SessionDep, authz: AuthzDep, request: Request) -> ApiKeys:
    return ApiKeys(session, authz, request.app.state.kms)


def get_policy(settings: SettingsDep) -> ClientTypePolicy:
    return ClientTypePolicy(settings.client_type_apps())


KeysDep = Annotated[ApiKeys, Depends(get_keys)]
PolicyDep = Annotated[ClientTypePolicy, Depends(get_policy)]


def _identity(request: Request) -> tuple[str, str] | None:
    h = request.headers
    uid = (h.get("x-uid") or "").strip()
    if not uid:
        return None
    return uid, (h.get("x-auth-uid") or "").strip() or uid


async def verified_tenant(request: Request, authz: AuthzDep) -> UUID:
    tenant = parse_tenant(request.headers.get("x-tenant-id"))
    if tenant is None:
        raise Unauthorized(t("common.tenantHeaderMissing"))
    who = _identity(request)
    if who is not None:
        await authz.operator(who[0], who[1], tenant)
    TenantScope.bind(tenant)
    return tenant


async def current_operator(
    request: Request, authz: AuthzDep, tenant: Annotated[UUID, Depends(verified_tenant)]
) -> Operator:
    who = _identity(request)
    if who is None:
        raise Unauthorized(t("common.signInFirst"))
    return await authz.operator(who[0], who[1], tenant)


async def require_manager(operator: Annotated[Operator, Depends(current_operator)]) -> Operator:
    if not operator.can_manage:
        raise Forbidden(t("access.manageRequired"))
    return operator


OperatorDep = Annotated[Operator, Depends(current_operator)]
ManagerDep = Annotated[Operator, Depends(require_manager)]


def get_scopes(authz: AuthzDep, keys: KeysDep, catalog: CatalogDep) -> ServiceScopes:
    return ServiceScopes(authz, keys, catalog.repo)


ScopesDep = Annotated[ServiceScopes, Depends(get_scopes)]


def get_onboarding(catalog: CatalogDep, scopes: ScopesDep) -> Onboarding:
    return Onboarding(catalog, scopes)


def get_board(
    operator: OperatorDep, catalog: CatalogDep, authz: AuthzDep, keys: KeysDep, scopes: ScopesDep
) -> ServiceBoard:
    return ServiceBoard(operator, catalog, authz, keys, scopes)


OnboardingDep = Annotated[Onboarding, Depends(get_onboarding)]
BoardDep = Annotated[ServiceBoard, Depends(get_board)]
