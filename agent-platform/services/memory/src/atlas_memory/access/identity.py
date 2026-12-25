from __future__ import annotations

from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from ..settings import get_settings

__all__ = ["Caller", "IdentityRelay", "outbound_headers"]

_IDENTITY_HEADERS = {"x-uid": "X-Uid", "x-auth-uid": "X-Auth-Uid", "x-tenant-id": "X-Tenant-Id"}


@dataclass(frozen=True)
class Caller:
    uid: str
    auth_uid: str
    caller_app: str = "unknown"

    @classmethod
    def from_headers(cls, headers: Mapping[str, str]) -> Caller | None:
        uid = (headers.get("x-uid") or "").strip()
        if not uid:
            return None
        return cls(
            uid=uid,
            auth_uid=(headers.get("x-auth-uid") or "").strip() or uid,
            caller_app=headers.get("x-caller-app") or "unknown",
        )


_outbound: ContextVar[dict[str, str] | None] = ContextVar("memory_outbound_identity", default=None)


def outbound_headers() -> dict[str, str]:
    return {**(_outbound.get() or {}), "X-Caller-App": get_settings().uc_app_code}


class IdentityRelay:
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
