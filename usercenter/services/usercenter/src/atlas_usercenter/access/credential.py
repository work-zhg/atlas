"""从请求里读出「这个人是谁」。

依次看：网关写的身份头 → Bearer → Cookie 里的访问 JWT。

★ 网关的 auth 路由已经验过 JWT、清掉了外部带来的身份头，只写 X-Uid、X-Tenant-Id 和
  X-Caller-App: gateway（和其他业务系统一样认它）。经网关透传过来的 /auth/*（我的信息、改密）
  带的是令牌本身，这里自己验签。
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from fastapi import Request

from ..auth.tokens import TokenError, keyring
from ..errors import Forbidden, Unauthorized
from ..settings import UCSettings
from .principal import Carrier

__all__ = [
    "ACCESS_COOKIE",
    "CSRF_COOKIE",
    "CSRF_HEADER",
    "REFRESH_COOKIE",
    "SAFE_METHODS",
    "PersonCredential",
    "check_csrf",
]


#: 访问 JWT（Path=/，网关和用户中心都认）
ACCESS_COOKIE = "uc_access"
#: 刷新令牌（Path=<前缀>/api/v1/auth：平时的业务请求根本不带它）
REFRESH_COOKIE = "uc_refresh"
CSRF_COOKIE = "uc_csrf"
CSRF_HEADER = "x-uc-csrf"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def check_csrf(request: Request) -> None:
    """双提交：Cookie 里的和请求头里的要一致。"""
    cookie = request.cookies.get(CSRF_COOKIE)
    if not cookie or cookie != request.headers.get(CSRF_HEADER):
        raise Forbidden("CSRF_FAILED", "请求校验失败，请刷新页面后重试")


@dataclass(frozen=True)
class PersonCredential:
    user_uuid: UUID
    session_uuid: UUID | None
    carrier: Carrier
    #: 网关写的租户：要和用户所属租户一致
    tenant_uuid: UUID | None = None

    @classmethod
    def read(cls, request: Request, settings: UCSettings) -> PersonCredential:
        h = request.headers
        if h.get("x-caller-app") == "gateway" and h.get("x-uid") and h.get("x-tenant-id"):
            try:
                return cls(UUID(h["x-uid"]), None, Carrier.GATEWAY, UUID(h["x-tenant-id"]))
            except ValueError as exc:
                raise Unauthorized("NOT_LOGGED_IN", "请先登录") from exc
        authz, carrier = h.get("authorization"), Carrier.COOKIE
        if authz:
            scheme, _, token = authz.partition(" ")
            token = token.strip()
            if scheme.lower() != "bearer" or not token:
                raise Unauthorized("TOKEN_INVALID", "登录凭据格式不对")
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
        raise Unauthorized("NOT_LOGGED_IN", "请先登录")

    def check_csrf(self, request: Request) -> None:
        """浏览器直接带 Cookie 来的写请求要校 CSRF（经网关的已在网关校过；
        Bearer 不会被浏览器自动带上）。"""
        if self.carrier == Carrier.COOKIE and request.method not in SAFE_METHODS:
            check_csrf(request)
