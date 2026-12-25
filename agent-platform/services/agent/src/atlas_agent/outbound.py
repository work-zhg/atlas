from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from atlas_tenancy import TenantScope

__all__ = [
    "CallIdentity",
    "IdentityScopeMiddleware",
    "caller_app",
    "current_identity",
    "outbound_headers",
    "use_identity",
]


def caller_app() -> str:
    from .settings import get_settings

    return get_settings().uc_app_code


@dataclass(frozen=True)
class CallIdentity:
    uid: UUID
    auth_uid: UUID
    tenant_id: str | None = None

    def headers(self) -> dict[str, str]:
        h = {"X-Uid": str(self.uid), "X-Auth-Uid": str(self.auth_uid)}
        if self.tenant_id:
            h["X-Tenant-Id"] = self.tenant_id
        return h


_current: ContextVar[CallIdentity | None] = ContextVar("atlas_call_identity", default=None)


def use_identity(ident: CallIdentity | None) -> None:
    _current.set(ident)


def current_identity() -> CallIdentity | None:
    return _current.get()


def outbound_headers() -> dict[str, str]:
    ident = _current.get()
    h = {**(ident.headers() if ident else {}), "X-Caller-App": caller_app()}
    if "X-Tenant-Id" not in h and (tenant := TenantScope.current()) is not None:
        h["X-Tenant-Id"] = str(tenant)
    return h


class IdentityScopeMiddleware:
    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        token = _current.set(None)
        try:
            await self.app(scope, receive, send)
        finally:
            _current.reset(token)
