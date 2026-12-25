from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any
from uuid import UUID

from atlas_tenancy import TENANT_HEADER, TenantScope

__all__ = ["CALLER_APP", "IdentityScopeMiddleware", "acting_as", "outbound_headers", "use_identity"]

CALLER_APP = "teamflow"

_uid: ContextVar[str | None] = ContextVar("tf_outbound_uid", default=None)


def use_identity(uid: UUID | str | None) -> None:
    _uid.set(str(uid) if uid else None)


@contextmanager
def acting_as(uid: UUID | str | None) -> Iterator[None]:
    token = _uid.set(str(uid) if uid else None)
    try:
        yield
    finally:
        _uid.reset(token)


def outbound_headers() -> dict[str, str]:
    h = {"X-Caller-App": CALLER_APP}
    uid = _uid.get()
    if uid:
        h["X-Uid"] = uid
    tenant = TenantScope.current()
    if tenant is not None:
        h[TENANT_HEADER] = str(tenant)
    return h


class IdentityScopeMiddleware:
    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        token = _uid.set(None)
        try:
            await self.app(scope, receive, send)
        finally:
            _uid.reset(token)
