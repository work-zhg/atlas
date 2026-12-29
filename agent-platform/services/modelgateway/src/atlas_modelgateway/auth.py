from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Annotated, Any
from uuid import UUID

from atlas_tenancy import TENANT_HEADER, TenantScope, parse_tenant
from atlas_ucclient import AuthzSnapshot, Snapshots, UserCenterClient
from fastapi import Depends, Request

from .errors import Forbidden, NotFound, Unauthorized
from .i18n import t
from .settings import GatewaySettings, get_settings

__all__ = [
    "MODEL_MANAGE",
    "Authz",
    "CallerApp",
    "CallerAppDep",
    "ClientAppDep",
    "IdentityHeadersMiddleware",
    "ManagerDep",
    "Operator",
    "OperatorDep",
    "PrincipalDep",
    "PrincipalGuard",
    "TenantDep",
    "outbound_headers",
    "use_outbound",
    "verified_tenant",
]

MODEL_MANAGE = "model:manage"

_IDENTITY_HEADERS = {"x-uid": "X-Uid", "x-auth-uid": "X-Auth-Uid", "x-tenant-id": "X-Tenant-Id"}

_outbound: ContextVar[dict[str, str] | None] = ContextVar("modelgw_outbound_identity", default=None)


def outbound_headers() -> dict[str, str]:
    headers = {**(_outbound.get() or {}), "X-Caller-App": get_settings().uc_app_code}
    tenant = TenantScope.current()
    if TENANT_HEADER not in headers and tenant is not None:
        headers[TENANT_HEADER] = str(tenant)
    return headers


def use_outbound(headers: dict[str, str] | None) -> None:
    _outbound.set(headers)


class IdentityHeadersMiddleware:
    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        got = {
            _IDENTITY_HEADERS[k.decode("latin-1")]: v.decode("latin-1")
            for k, v in scope.get("headers") or []
            if k.decode("latin-1") in _IDENTITY_HEADERS and v
        }
        token = _outbound.set(got or None)
        try:
            await self.app(scope, receive, send)
        finally:
            _outbound.reset(token)


@dataclass(frozen=True)
class Operator:
    uid: str
    auth_uid: str
    tenant: UUID | None = None
    operations: frozenset[str] = field(default_factory=frozenset)

    @property
    def can_manage(self) -> bool:
        return MODEL_MANAGE in self.operations


class Authz:
    def __init__(self, client: UserCenterClient, ttl_s: Callable[[], float]) -> None:
        self._client = client
        self._snapshots = Snapshots(ttl_s)

    async def of(self, auth_uid: str, tenant: UUID) -> AuthzSnapshot:
        try:
            snap = await self._snapshots.of(self._client, auth_uid, tenant)
        except NotFound as exc:
            raise Unauthorized(t("common.signInFirst")) from exc
        if snap.disabled:
            raise Unauthorized(t("common.accountDisabled"))
        return snap


def _authz(request: Request) -> Authz:
    authz: Authz = request.app.state.authz
    return authz


async def verified_tenant(request: Request) -> UUID:
    tenant = parse_tenant(request.headers.get("x-tenant-id"))
    if tenant is None:
        raise Unauthorized(t("common.tenantHeaderMissing"))
    h = request.headers
    uid = (h.get("x-uid") or "").strip()
    if uid:
        auth_uid = (h.get("x-auth-uid") or "").strip() or uid
        snap = await _authz(request).of(auth_uid, tenant)
        if snap.tenant is not None and snap.tenant != tenant:
            raise Unauthorized(t("common.tenantMismatch"))
    TenantScope.bind(tenant)
    return tenant


class PrincipalGuard:
    @staticmethod
    async def require_user(
        request: Request, tenant: Annotated[UUID, Depends(verified_tenant)]
    ) -> Operator:
        h = request.headers
        uid = (h.get("x-uid") or "").strip()
        if not uid:
            raise Unauthorized(t("common.signInFirst"))
        auth_uid = (h.get("x-auth-uid") or "").strip() or uid
        snap = await _authz(request).of(auth_uid, tenant)
        return Operator(uid=uid, auth_uid=auth_uid, tenant=tenant, operations=snap.operations)

    @staticmethod
    async def require_manager(
        operator: Annotated[Operator, Depends(PrincipalGuard.require_user)],
    ) -> Operator:
        if not operator.can_manage:
            raise Forbidden(t("model.needManager"))
        return operator

    @staticmethod
    def caller(request: Request) -> str:
        return (request.headers.get("x-caller-app") or "").strip()

    @staticmethod
    def require_caller_app(settings: GatewaySettings, client_type: str, caller: str) -> CallerApp:
        apps = settings.client_type_apps().get(client_type)
        if apps is None:
            raise NotFound(t("key.unknownClientType", type=client_type), code="CLIENT_TYPE_UNKNOWN")
        if caller not in apps:
            raise Forbidden(
                t("key.appNotAllowed", app=caller or t("app.unknown"), type=client_type),
                code="CLIENT_TYPE_FORBIDDEN",
            )
        return CallerApp(caller)

    @staticmethod
    async def require_owner_app(
        client_type: str,
        _: Annotated[UUID, Depends(verified_tenant)],
        settings: Annotated[GatewaySettings, Depends(get_settings)],
        caller: Annotated[str, Depends(PrincipalGuard.caller)],
    ) -> CallerApp:
        return PrincipalGuard.require_caller_app(settings, client_type, caller)

    @staticmethod
    async def principal(
        request: Request,
        settings: Annotated[GatewaySettings, Depends(get_settings)],
        tenant: Annotated[UUID, Depends(verified_tenant)],
        caller: Annotated[str, Depends(PrincipalGuard.caller)],
    ) -> Operator | CallerApp:
        if any(caller in apps for apps in settings.client_type_apps().values()):
            return CallerApp(caller)
        return await PrincipalGuard.require_user(request, tenant)


@dataclass(frozen=True)
class CallerApp:
    code: str

    @property
    def actor(self) -> str:
        return f"app:{self.code}"


TenantDep = Annotated[UUID, Depends(verified_tenant)]
CallerAppDep = Annotated[str, Depends(PrincipalGuard.caller)]
ClientAppDep = Annotated[CallerApp, Depends(PrincipalGuard.require_owner_app)]
PrincipalDep = Annotated[Operator | CallerApp, Depends(PrincipalGuard.principal)]
OperatorDep = Annotated[Operator, Depends(PrincipalGuard.require_user)]
ManagerDep = Annotated[Operator, Depends(PrincipalGuard.require_manager)]
