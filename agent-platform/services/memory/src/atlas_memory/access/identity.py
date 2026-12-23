"""身份（内网身份传递 §3）：请求头里的调用用户，以及作用域管理接口的操作码。

    X-Uid         谁在用
    X-Auth-Uid    按谁的权限判，缺省 = X-Uid。数据权限（§3.7）按它校验
    X-Tenant-Id   租户（必填）：带了 X-Uid 的请求经用户中心核对「这个人在这个租户里」，然后进入
                  这个租户，数据按它自动过滤（atlas_tenancy）
    X-Caller-App  直接调用方（atlas …）。★ 只用于追溯：本服务不做应用级访问控制，
                  允许多个客户端读写同一份数据（§3.2）

★ 「谁在访问」和「访问哪个实例」分开（§3.7）：实例永远由接口参数给出（作用域编码 + 关联主键），
  请求头只在作用域打开数据权限开关时用来回答「这个人能不能访问」。
★ 出站透传：本服务调用户中心时原样带上本次请求的身份请求头，X-Caller-App 换成本服务的应用编码。
★ 与其它服务各自实现，不抽公共包（规则只有几十行）。
"""

from __future__ import annotations

from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from atlas_tenancy import TenantScope

from ..settings import get_settings

__all__ = ["Caller", "IdentityRelay", "outbound_headers"]

#: 入站（小写）→ 出站请求头
_IDENTITY_HEADERS = {"x-uid": "X-Uid", "x-auth-uid": "X-Auth-Uid", "x-tenant-id": "X-Tenant-Id"}


@dataclass(frozen=True)
class Caller:
    #: 谁在用（X-Uid）
    uid: str
    #: 按谁的权限判（X-Auth-Uid，缺省 = uid）
    auth_uid: str
    caller_app: str = "unknown"

    @classmethod
    def from_headers(cls, headers: Mapping[str, str]) -> Caller | None:
        """没有 X-Uid 时为 None（数据权限开关关闭的作用域不需要它）。"""
        uid = (headers.get("x-uid") or "").strip()
        if not uid:
            return None
        return cls(
            uid=uid,
            auth_uid=(headers.get("x-auth-uid") or "").strip() or uid,
            caller_app=headers.get("x-caller-app") or "unknown",
        )


# ───────────────────────────── 出站身份


_outbound: ContextVar[dict[str, str] | None] = ContextVar("memory_outbound_identity", default=None)


def outbound_headers() -> dict[str, str]:
    return {**(_outbound.get() or {}), "X-Caller-App": get_settings().uc_app_code}


class IdentityRelay:
    """每个请求：把入站的身份请求头设为出站身份（透传而不是重算），结束时还原。纯 ASGI。"""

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
            # 每个请求从「没有租户」开始，由 authz.verified_tenant 进入
            with TenantScope.isolated():
                await self.app(scope, receive, send)
        finally:
            _outbound.reset(token)


# ───────────────────────────── 租户
