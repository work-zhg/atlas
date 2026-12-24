"""用户中心的授权快照，和数据接口的入口：核对租户并进入它。"""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from atlas_tenancy import TenantScope, parse_tenant
from atlas_ucclient import AuthzSnapshot, Snapshots, UserCenterClient
from fastapi import Request

from ..errors import Forbidden, NotFound, Unauthorized
from .identity import Caller

__all__ = ["Authz", "verified_tenant"]


class Authz:
    """授权快照：在这个租户里向用户中心取，短时缓存。"""

    def __init__(self, client: UserCenterClient, ttl_s: Callable[[], float]) -> None:
        self._client = client
        self._snapshots = Snapshots(ttl_s)

    async def of(self, auth_uid: str, tenant: UUID) -> AuthzSnapshot:
        """不在这个租户里、不存在、停用 → 401；企业没开通 → 403；用户中心不可用 → 503。"""
        try:
            snap = await self._snapshots.of(self._client, auth_uid, tenant)
        except NotFound as exc:
            raise Unauthorized("请先登录") from exc
        if snap.disabled:
            raise Unauthorized("账号已停用")
        return snap


async def verified_tenant(request: Request) -> UUID:
    """数据接口的入口：取请求头里的租户，核对后进入它（之后的读写按它自动过滤）。

    带了调用用户的，经用户中心核对他在这个租户里；没带的（数据权限开关关闭的作用域）是内网
    服务替自己的租户调用，按请求头。

    ★ 不知道租户状态、只认权限：租户停用、到期后，用户中心给这个人的快照里 can_access 为假，
      这里一律 403。
    """
    tenant = parse_tenant(request.headers.get("x-tenant-id"))
    if tenant is None:
        raise Unauthorized("缺少租户（X-Tenant-Id）")
    caller = Caller.from_headers(request.headers)
    if caller is not None:
        authz: Authz = request.app.state.authz
        snap = await authz.of(caller.auth_uid, tenant)
        if snap.tenant is not None and snap.tenant != tenant:
            raise Unauthorized("请求头里的租户和用户所属的不一致")
        if not snap.can_access:
            raise Forbidden("没有使用权限")
    TenantScope.bind(tenant)
    return tenant
