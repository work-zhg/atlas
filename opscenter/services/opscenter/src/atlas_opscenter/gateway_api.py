"""业务系统运营接口的契约，和按系统取它的入口（c4-model/opscenter/code-gateway.html）。

    OpsGateway            按系统编码取客户端；列出声明了某种能力的系统
    UserCenterOpsApi      只有用户中心实现：租户目录、应用目录
    TenantLifecycleApi    每个存租户数据的系统都实现：创建、列初始化项、删除

★ 份额、系统参数、系统任务、沙箱模板这些契约没有对应的类：运营中心自己不用，是控制台的页面经系统
  代理（api/systems.py，白名单 proxy_allowed）直接读写的。
失败一律抛 CallFailed，由调用方决定重试还是转述给人。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from atlas_opsapi import OperatorStamp

from .gateway import Capability, OpsClient, SystemEntry

__all__ = ["OpsGateway", "TenantLifecycleApi", "UserCenterOpsApi"]


class UserCenterOpsApi:
    """租户目录和应用目录。创建、挡住、删除都带幂等键，可以重做。"""

    def __init__(self, client: OpsClient, system: str, stamp: OperatorStamp) -> None:
        self._client, self._system, self._stamp = client, system, stamp

    async def _call(self, method: str, path: str, payload: Any = None, **kw: Any) -> Any:
        return await self._client.call(self._system, method, path, payload, stamp=self._stamp, **kw)

    # ── 租户

    async def tenants(self) -> list[dict[str, Any]]:
        """全部租户（带是不是系统租户）。"""
        return list(await self._call("GET", "/tenants") or [])

    async def search(self, params: Mapping[str, Any]) -> dict[str, Any]:
        """一页租户 → {data, total, counts}。"""
        return dict(await self._call("GET", "/tenants/search", params=dict(params)))

    async def tenant(self, tenant_uuid: UUID) -> dict[str, Any]:
        """没有这个租户抛 CallFailed(status=404)。"""
        return dict(await self._call("GET", f"/tenants/{tenant_uuid}") or {})

    async def code_taken(self, code: str) -> bool:
        return bool((await self._call("GET", f"/tenant-codes/{code}") or {}).get("taken"))

    async def create_tenant(self, spec: Mapping[str, Any]) -> dict[str, Any]:
        """按 uuid 幂等；没带首个管理员的密码就生成临时密码，只在这一次的返回里。"""
        return dict(await self._call("POST", "/tenants", spec) or {})

    async def update_tenant(self, tenant_uuid: UUID, data: Mapping[str, Any]) -> dict[str, Any]:
        return dict(await self._call("PATCH", f"/tenants/{tenant_uuid}", data))

    async def set_blocked(self, tenant_uuid: UUID, blocked: bool) -> None:
        """停用、恢复只在这里做：挡住后这个租户的人登录不了，取授权一律无权限。"""
        await self._call("POST", f"/tenants/{tenant_uuid}/{'block' if blocked else 'unblock'}")

    async def delete_tenant(self, tenant_uuid: UUID) -> dict[str, Any]:
        return dict(await self._call("DELETE", f"/tenants/{tenant_uuid}") or {})

    async def reissue_admin_password(self, tenant_uuid: UUID) -> dict[str, Any]:
        return dict(await self._call("POST", f"/tenants/{tenant_uuid}/admin-password"))

    # ── 应用目录

    async def apps(self) -> list[dict[str, Any]]:
        return list(await self._call("GET", "/apps") or [])

    async def tenant_apps(self, tenant_uuid: UUID | str) -> list[dict[str, Any]]:
        return list(await self._call("GET", f"/tenants/{tenant_uuid}/apps") or [])

    async def enable_app(self, tenant_uuid: UUID | str, app_uuid: UUID | str, on: bool) -> None:
        await self._call("PUT", f"/tenants/{tenant_uuid}/apps/{app_uuid}", {"enabled": on})

    async def upsert_app(self, code: str, spec: Mapping[str, Any]) -> dict[str, Any]:
        """运营中心自己的目录，按编码幂等。"""
        return dict(await self._call("PUT", f"/catalog/apps/{code}", spec))


class TenantLifecycleApi:
    """一个业务系统的租户创建、删除（地址由运营接口库定好）。都能重做。"""

    def __init__(self, client: OpsClient, system: str, stamp: OperatorStamp) -> None:
        self._client, self._system, self._stamp = client, system, stamp

    async def create(self, tenant_uuid: UUID, body: Mapping[str, Any]) -> dict[str, Any]:
        """body：{params 这个系统的参数, setup 初始化开关, basics 企业基本信息}。返回里的 setup 是
        每个初始化项的结果。"""
        return dict(
            await self._client.call(
                self._system, "PUT", f"/tenants/{tenant_uuid}", body, stamp=self._stamp
            )
            or {}
        )

    async def setup_items(self) -> list[dict[str, Any]]:
        got = await self._client.call(self._system, "GET", "/tenant-setup", stamp=self._stamp)
        return list(got or [])

    async def delete(self, tenant_uuid: UUID) -> dict[str, Any]:
        """删一批 → {deleted, remaining}；remaining 为真就再调。"""
        return dict(
            await self._client.call(
                self._system, "DELETE", f"/tenants/{tenant_uuid}", stamp=self._stamp
            )
            or {}
        )


class OpsGateway:
    def __init__(self, client: OpsClient) -> None:
        self._client = client
        self.registry = client.registry

    def systems(self, capability: Capability) -> list[SystemEntry]:
        """声明了这种能力、并且部署了的系统，按登记顺序。"""
        return self.registry.with_capability(capability)

    def user_center(self, stamp: OperatorStamp) -> UserCenterOpsApi:
        return UserCenterOpsApi(self._client, self.registry.user_center.code, stamp)

    def lifecycle(self, system: str, stamp: OperatorStamp) -> TenantLifecycleApi:
        return TenantLifecycleApi(self._client, system, stamp)
