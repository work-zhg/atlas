"""管理接口的身份与操作码（内网身份传递 §3）。

    X-Uid         谁在用（管理端经网关登录后由网关写入）
    X-Auth-Uid    按谁的权限判，缺省 = X-Uid
    X-Tenant-Id   租户（必填）：带了 X-Uid 的经用户中心核对「这个人在这个租户里」，然后进入这个
                  租户，数据按它自动过滤（atlas_tenancy）。网关（数据面）不看它：按 Key 认出租户
    X-Caller-App  直接调用方（atlas …）：客户端 Key 的接口按它判断能不能操作这个类型

    MODEL_MANAGE  账号、模型、线路的登记和修改，设公有 / 私有，给私有模型授权；
                  客户端 Key 的新建、分配模型、重置、停用、启用、删除；全部个人 Key 的停用、删除；
                  本租户全部调用记录
                  「能用哪些模型」不靠操作码，靠数据权限（管理员持有「全部模型 · Owner」）

★ 出站透传：本服务调用户中心时带上本次请求的身份请求头，X-Caller-App 换成本服务的应用编码。
★ 与其它服务各自实现，不抽公共包（规则只有几十行）。
"""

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

#: 入站（小写）→ 出站请求头
_IDENTITY_HEADERS = {"x-uid": "X-Uid", "x-auth-uid": "X-Auth-Uid", "x-tenant-id": "X-Tenant-Id"}

_outbound: ContextVar[dict[str, str] | None] = ContextVar("modelgw_outbound_identity", default=None)


def outbound_headers() -> dict[str, str]:
    """调用户中心带的请求头。没透传到租户（后台任务、命令行）时写当前租户。"""
    headers = {**(_outbound.get() or {}), "X-Caller-App": get_settings().uc_app_code}
    tenant = TenantScope.current()
    if TENANT_HEADER not in headers and tenant is not None:
        headers[TENANT_HEADER] = str(tenant)
    return headers


def use_outbound(headers: dict[str, str] | None) -> None:
    """设置本任务之后调用户中心时带的身份（命令行、对账任务没有入站请求时用）。"""
    _outbound.set(headers)


class IdentityHeadersMiddleware:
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
            await self.app(scope, receive, send)
        finally:
            _outbound.reset(token)


@dataclass(frozen=True)
class Operator:
    #: 谁在操作（X-Uid）：登记模型时成为数据的所有者、授权时作为操作人交给用户中心
    uid: str
    #: 按谁的权限判（X-Auth-Uid）
    auth_uid: str
    tenant: UUID | None = None
    operations: frozenset[str] = field(default_factory=frozenset)

    @property
    def can_manage(self) -> bool:
        return MODEL_MANAGE in self.operations


class Authz:
    """管理接口的授权快照：在这个租户里向用户中心取，短时缓存。"""

    def __init__(self, client: UserCenterClient, ttl_s: Callable[[], float]) -> None:
        self._client = client
        self._snapshots = Snapshots(ttl_s)

    async def of(self, auth_uid: str, tenant: UUID) -> AuthzSnapshot:
        """不在这个租户里、不存在、停用 → 401；企业没开通模型平台 → 403；用户中心不可用 → 503。"""
        try:
            snap = await self._snapshots.of(self._client, auth_uid, tenant)
        except NotFound as exc:
            raise Unauthorized("请先登录") from exc
        if snap.disabled:
            raise Unauthorized("账号已停用")
        return snap


def _authz(request: Request) -> Authz:
    authz: Authz = request.app.state.authz
    return authz


async def verified_tenant(request: Request) -> UUID:
    """管理接口、内部接口的入口：取请求头里的租户，核对后进入它（之后的读写按它自动过滤）。

    带了用户的经用户中心核对他在这个租户里；没带的（应用替自己的租户调内部接口）按请求头。
    租户已停用（运营接口）的一律 403。
    """
    tenant = parse_tenant(request.headers.get("x-tenant-id"))
    if tenant is None:
        raise Unauthorized("缺少租户（X-Tenant-Id）")
    h = request.headers
    uid = (h.get("x-uid") or "").strip()
    if uid:
        auth_uid = (h.get("x-auth-uid") or "").strip() or uid
        snap = await _authz(request).of(auth_uid, tenant)
        if snap.tenant is not None and snap.tenant != tenant:
            raise Unauthorized("请求头里的租户和用户所属的不一致")
    TenantScope.bind(tenant)
    return tenant


class PrincipalGuard:
    """认出是谁在调，判断能不能调这一类接口。三种身份：登录的人、模型管理员、受信任的内部应用。

    写成 FastAPI 依赖用（下面的 …Dep）；require_caller_app 也可以直接调（类型在请求体里的旧接口）。
    """

    @staticmethod
    async def require_user(
        request: Request, tenant: Annotated[UUID, Depends(verified_tenant)]
    ) -> Operator:
        h = request.headers
        uid = (h.get("x-uid") or "").strip()
        if not uid:
            raise Unauthorized("请先登录")
        auth_uid = (h.get("x-auth-uid") or "").strip() or uid
        snap = await _authz(request).of(auth_uid, tenant)
        return Operator(uid=uid, auth_uid=auth_uid, tenant=tenant, operations=snap.operations)

    @staticmethod
    async def require_manager(
        operator: Annotated[Operator, Depends(PrincipalGuard.require_user)],
    ) -> Operator:
        if not operator.can_manage:
            raise Forbidden("没有模型管理权限（model:manage）")
        return operator

    @staticmethod
    def caller(request: Request) -> str:
        """没写就是空：按「未知应用」拒（403），不回 422。"""
        return (request.headers.get("x-caller-app") or "").strip()

    @staticmethod
    def require_caller_app(settings: GatewaySettings, client_type: str, caller: str) -> CallerApp:
        """这个应用能不能操作这一类客户端 Key（系统参数 client_key.types 登记所属应用）。"""
        apps = settings.client_type_apps().get(client_type)
        if apps is None:
            raise NotFound(f"没有登记的客户端类型：{client_type}", code="CLIENT_TYPE_UNKNOWN")
        if caller not in apps:
            raise Forbidden(
                f"应用 {caller or '（未知）'} 不能操作客户端类型 {client_type}",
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
        """路径里有 {client_type} 的接口：调用方要是它的所属应用。"""
        return PrincipalGuard.require_caller_app(settings, client_type, caller)

    @staticmethod
    async def principal(
        request: Request,
        settings: Annotated[GatewaySettings, Depends(get_settings)],
        tenant: Annotated[UUID, Depends(verified_tenant)],
        caller: Annotated[str, Depends(PrincipalGuard.caller)],
    ) -> Operator | CallerApp:
        """受信任的应用（有自己的客户端类型）按应用算，其余按人算。

        ★ 经外网网关来的 X-Caller-App 一律被改写成 gateway，冒充不了应用。
        """
        if any(caller in apps for apps in settings.client_type_apps().values()):
            return CallerApp(caller)
        return await PrincipalGuard.require_user(request, tenant)


@dataclass(frozen=True)
class CallerApp:
    """直接调用的应用（X-Caller-App），替自己的租户调，不看是哪个人。"""

    code: str

    @property
    def actor(self) -> str:
        """记进审计的操作人。"""
        return f"app:{self.code}"


TenantDep = Annotated[UUID, Depends(verified_tenant)]
CallerAppDep = Annotated[str, Depends(PrincipalGuard.caller)]
ClientAppDep = Annotated[CallerApp, Depends(PrincipalGuard.require_owner_app)]
PrincipalDep = Annotated[Operator | CallerApp, Depends(PrincipalGuard.principal)]
OperatorDep = Annotated[Operator, Depends(PrincipalGuard.require_user)]
ManagerDep = Annotated[Operator, Depends(PrincipalGuard.require_manager)]
