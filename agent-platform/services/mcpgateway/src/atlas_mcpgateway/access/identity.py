from __future__ import annotations

from contextvars import ContextVar
from typing import Any

from atlas_tenancy import TENANT_HEADER, TenantScope

from ..settings import get_settings

__all__ = ["IdentityHeadersMiddleware", "outbound_headers", "use_outbound"]

_IDENTITY_HEADERS = {"x-uid": "X-Uid", "x-auth-uid": "X-Auth-Uid", "x-tenant-id": "X-Tenant-Id"}

_outbound: ContextVar[dict[str, str] | None] = ContextVar("mcpgw_outbound_identity", default=None)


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
