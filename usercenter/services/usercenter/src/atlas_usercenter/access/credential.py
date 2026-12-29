from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from fastapi import Request

from ..auth.tokens import TokenError, keyring
from ..errors import Forbidden, Unauthorized
from ..i18n import t
from ..settings import UCSettings
from .principal import Carrier

__all__ = [
    "ACCESS_COOKIE",
    "CSRF_COOKIE",
    "CSRF_HEADER",
    "LOCALE_COOKIE",
    "REFRESH_COOKIE",
    "SAFE_METHODS",
    "PersonCredential",
    "check_csrf",
]


ACCESS_COOKIE = "uc_access"
REFRESH_COOKIE = "uc_refresh"
CSRF_COOKIE = "uc_csrf"
LOCALE_COOKIE = "uc_locale"
CSRF_HEADER = "x-uc-csrf"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def check_csrf(request: Request) -> None:
    cookie = request.cookies.get(CSRF_COOKIE)
    if not cookie or cookie != request.headers.get(CSRF_HEADER):
        raise Forbidden("CSRF_FAILED", t("csrf.failed"))


@dataclass(frozen=True)
class PersonCredential:
    user_uuid: UUID
    session_uuid: UUID | None
    carrier: Carrier
    tenant_uuid: UUID | None = None

    @classmethod
    def read(cls, request: Request, settings: UCSettings) -> PersonCredential:
        h = request.headers
        if h.get("x-caller-app") == "gateway" and h.get("x-uid") and h.get("x-tenant-id"):
            try:
                return cls(UUID(h["x-uid"]), None, Carrier.GATEWAY, UUID(h["x-tenant-id"]))
            except ValueError as exc:
                raise Unauthorized("NOT_LOGGED_IN", t("common.signInFirst")) from exc
        authz, carrier = h.get("authorization"), Carrier.COOKIE
        if authz:
            scheme, _, token = authz.partition(" ")
            token = token.strip()
            if scheme.lower() != "bearer" or not token:
                raise Unauthorized("TOKEN_INVALID", t("token.badFormat"))
            carrier = Carrier.BEARER
        else:
            token = request.cookies.get(ACCESS_COOKIE) or ""
        if token:
            try:
                c = keyring(settings).verify(token)
            except TokenError as exc:
                msg = "登录已过期" if exc.code == "TOKEN_EXPIRED" else "登录凭据无效，请重新登录"
                raise Unauthorized(exc.code, msg) from exc
            return cls(c.user_uuid, c.session_uuid, carrier)
        raise Unauthorized("NOT_LOGGED_IN", t("common.signInFirst"))

    def check_csrf(self, request: Request) -> None:
        if self.carrier == Carrier.COOKIE and request.method not in SAFE_METHODS:
            check_csrf(request)
