from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Annotated, Any
from uuid import UUID

from atlas_tenancy import TENANT_HEADER, TenantScope, parse_tenant
from atlas_ucclient import AuthzSnapshot
from fastapi import Depends, HTTPException, Request

from ..errors import NotFound, Unavailable
from ..i18n import t
from ..settings import get_settings

logger = logging.getLogger(__name__)

__all__ = [
    "IdentityHeadersMiddleware",
    "IdentityRelay",
    "Principal",
    "current_principal",
    "verified_tenant",
]

_IDENTITY_HEADERS = {"x-uid": "X-Uid", "x-auth-uid": "X-Auth-Uid", "x-tenant-id": "X-Tenant-Id"}

KB_OPERATIONS = frozenset({"kb:create"})


@dataclass(frozen=True)
class Principal:
    uid: str
    auth_uid: str = ""
    caller_app: str = "unknown"
    operations: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if not self.auth_uid:
            object.__setattr__(self, "auth_uid", self.uid)

    def has(self, op: str) -> bool:
        return op in self.operations


_outbound: ContextVar[dict[str, str] | None] = ContextVar("kb_outbound_identity", default=None)


class IdentityRelay:
    @staticmethod
    @contextmanager
    def bind(asgi_scope: Any) -> Iterator[None]:
        got = {
            _IDENTITY_HEADERS[k.decode("latin-1")]: v.decode("latin-1")
            for k, v in asgi_scope.get("headers") or []
            if k.decode("latin-1") in _IDENTITY_HEADERS and v
        }
        token = _outbound.set(got or None)
        try:
            yield
        finally:
            _outbound.reset(token)

    @staticmethod
    def outbound_headers() -> dict[str, str]:
        headers = {**(_outbound.get() or {}), "X-Caller-App": get_settings().uc_app_code}
        tenant = TenantScope.current()
        if TENANT_HEADER not in headers and tenant is not None:
            headers[TENANT_HEADER] = str(tenant)
        return headers


class IdentityHeadersMiddleware:
    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        with IdentityRelay.bind(scope):
            await self.app(scope, receive, send)


async def _snapshot(request: Request, auth_uid: str, tenant: UUID) -> AuthzSnapshot:
    try:
        snap: AuthzSnapshot = await request.app.state.runtime.user_center.snapshot(auth_uid, tenant)
    except NotFound as exc:
        raise HTTPException(status_code=401, detail=t("common.signInFirst")) from exc
    except Unavailable as exc:
        raise HTTPException(status_code=503, detail=t("access.cannotCheck")) from exc
    return snap


async def verified_tenant(request: Request) -> UUID:
    tenant = parse_tenant(request.headers.get("x-tenant-id"))
    if tenant is None:
        raise HTTPException(status_code=401, detail=t("common.tenantHeaderMissing"))
    h = request.headers
    uid = (h.get("x-uid") or "").strip()
    if not uid:
        raise HTTPException(status_code=401, detail=t("common.signInFirst"))
    auth_uid = (h.get("x-auth-uid") or "").strip() or uid
    snap = await _snapshot(request, auth_uid, tenant)
    if snap.tenant is not None and snap.tenant != tenant:
        raise HTTPException(status_code=401, detail=t("common.tenantMismatch"))
    TenantScope.bind(tenant)
    return tenant


async def current_principal(
    request: Request, tenant: Annotated[UUID, Depends(verified_tenant)]
) -> Principal:
    h = request.headers
    uid = (h.get("x-uid") or "").strip()
    auth_uid = (h.get("x-auth-uid") or "").strip() or uid
    caller = (h.get("x-caller-app") or "").strip() or "unknown"
    if not uid:
        raise HTTPException(status_code=401, detail=t("common.signInFirst"))
    snap = await _snapshot(request, auth_uid, tenant)
    if snap.disabled:
        raise HTTPException(status_code=401, detail=t("common.accountDisabled"))
    if not snap.can_access:
        raise HTTPException(status_code=403, detail=t("access.noApp"))
    return Principal(uid=uid, auth_uid=auth_uid, caller_app=caller, operations=snap.operations)
