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
    def __init__(self, client: UserCenterClient, ttl_s: Callable[[], float]) -> None:
        self._client = client
        self._snapshots = Snapshots(ttl_s)

    async def of(self, auth_uid: str, tenant: UUID) -> AuthzSnapshot:
        try:
            snap = await self._snapshots.of(self._client, auth_uid, tenant)
        except NotFound as exc:
            raise Unauthorized("请先登录") from exc
        if snap.disabled:
            raise Unauthorized("账号已停用")
        return snap


async def verified_tenant(request: Request) -> UUID:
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
