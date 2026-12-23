"""用户中心的授权快照，和数据接口的入口：核对租户并进入它。"""

from __future__ import annotations

import logging
import time
from typing import Annotated, Any
from uuid import UUID

import httpx
from atlas_servicekit import internal_client
from atlas_tenancy import TENANT_HEADER, TenantScope, parse_tenant
from fastapi import Depends, Request

from ..errors import Forbidden, Unauthorized, Unavailable
from ..settings import MemorySettings, get_settings
from .identity import Caller, outbound_headers

logger = logging.getLogger(__name__)

__all__ = ["AuthzSnapshots", "verified_tenant"]


class _Cache:
    """(auth-uid, 租户) → (过期时刻, 用户中心给的授权快照)。只缓存成功结果。"""

    def __init__(self) -> None:
        self._rows: dict[tuple[str, UUID], tuple[float, dict[str, Any]]] = {}

    def get(self, key: tuple[str, UUID]) -> dict[str, Any] | None:
        row = self._rows.get(key)
        if row is None or row[0] < time.monotonic():
            self._rows.pop(key, None)
            return None
        return row[1]

    def put(self, key: tuple[str, UUID], snap: dict[str, Any], ttl: float) -> None:
        if len(self._rows) > 10_000:
            self._rows.clear()
        self._rows[key] = (time.monotonic() + ttl, snap)


#: 测试替换用（生产为 None，走真实网络）
_transport: httpx.AsyncBaseTransport | None = None


class AuthzSnapshots:
    """用户中心的授权快照（/open/v1/users/{uid}/authz），短时缓存。"""

    def __init__(self) -> None:
        self._cache = _Cache()

    async def of(self, settings: MemorySettings, auth_uid: str, tenant: UUID) -> dict[str, Any]:
        """在这个租户里取这个人的快照（请求头带着 X-Tenant-Id）；不在这个租户里是 404。"""
        hit = self._cache.get((auth_uid, tenant))
        if hit is not None:
            return hit
        try:
            async with internal_client("usercenter", timeout=5.0, transport=_transport) as client:
                r = await client.get(
                    f"{settings.uc_base_url.rstrip('/')}/open/v1/users/{auth_uid}/authz",
                    headers={**outbound_headers(), TENANT_HEADER: str(tenant)},
                )
        except httpx.HTTPError as exc:
            logger.warning("取授权快照失败（用户中心不可达）：%s", exc)
            raise Unavailable("暂时无法校验身份，请稍后重试") from exc
        if r.status_code in (401, 404):
            raise Unauthorized("请先登录")
        if r.status_code != 200:
            logger.warning("授权快照返回 %s：%s", r.status_code, r.text[:200])
            raise Unavailable("暂时无法校验身份，请稍后重试")
        snap: dict[str, Any] = r.json()
        if (snap.get("user") or {}).get("status") == "disabled":
            raise Unauthorized("账号已停用")
        self._cache.put((auth_uid, tenant), snap, settings.authz_ttl_s)
        return snap


_snapshots = AuthzSnapshots()


async def verified_tenant(
    request: Request, settings: Annotated[MemorySettings, Depends(get_settings)]
) -> UUID:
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
        snap = await _snapshots.of(settings, caller.auth_uid, tenant)
        claimed = parse_tenant((snap.get("user") or {}).get("tenant_id"))
        if claimed is not None and claimed != tenant:
            raise Unauthorized("请求头里的租户和用户所属的不一致")
        if not snap.get("can_access"):
            raise Forbidden("没有使用权限")
    TenantScope.bind(tenant)
    return tenant
