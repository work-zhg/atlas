from __future__ import annotations

from collections.abc import Mapping
from typing import Any, NotRequired, TypedDict
from uuid import UUID

from atlas_opsapi import OperatorStamp
from atlas_ucclient import TenantStatus, UserStatus

from .gateway import Capability, OpsClient, SystemEntry

__all__ = [
    "AdminInfo",
    "OpsGateway",
    "TenantAdminPassword",
    "TenantAppInfo",
    "TenantCounts",
    "TenantCreated",
    "TenantInfo",
    "TenantLifecycleApi",
    "TenantsFound",
    "UserCenterOpsApi",
]


class TenantInfo(TypedDict):
    """租户目录里的一个租户。"""

    id: str
    code: str
    name: str
    status: TenantStatus
    usable: bool
    max_users: int | None
    expires_at: str | None
    is_system: bool
    created_at: str
    version: int
    admin_id: str | None
    users: NotRequired[int]


class TenantCounts(TypedDict):
    """各筛选的个数（全部租户的，不随搜索词变）。"""

    all: int
    active: int
    expiring: int
    suspended: int
    closed: int


class TenantsFound(TypedDict):
    data: list[TenantInfo]
    total: int
    counts: TenantCounts


class AdminInfo(TypedDict):
    id: str
    account: str
    name: str


class TenantAdminPassword(TypedDict):
    admin: AdminInfo
    temp_password: str


class TenantCreated(TypedDict):
    tenant: TenantInfo
    admin: AdminInfo
    temp_password: str | None


class AppBrief(TypedDict):
    id: str
    name: str
    code: str | None
    icon: str | None
    status: UserStatus


class TenantAppInfo(TypedDict):
    app: AppBrief
    enabled: bool
    enabled_at: str | None


class UserCenterOpsApi:
    def __init__(self, client: OpsClient, system: str, stamp: OperatorStamp) -> None:
        self._client, self._system, self._stamp = client, system, stamp

    async def _call(self, method: str, path: str, payload: Any = None, **kw: Any) -> Any:
        return await self._client.call(self._system, method, path, payload, stamp=self._stamp, **kw)

    async def tenants(self) -> list[TenantInfo]:
        return list(await self._call("GET", "/tenants") or [])

    async def search(self, params: Mapping[str, Any]) -> TenantsFound:
        found: TenantsFound = await self._call("GET", "/tenants/search", params=dict(params))
        return found

    async def tenant(self, tenant_uuid: UUID) -> TenantInfo:
        found: TenantInfo = await self._call("GET", f"/tenants/{tenant_uuid}")
        return found

    async def code_taken(self, code: str) -> bool:
        return bool((await self._call("GET", f"/tenant-codes/{code}") or {}).get("taken"))

    async def create_tenant(self, spec: Mapping[str, Any]) -> TenantCreated:
        created: TenantCreated = await self._call("POST", "/tenants", spec)
        return created

    async def update_tenant(self, tenant_uuid: UUID, data: Mapping[str, Any]) -> TenantInfo:
        updated: TenantInfo = await self._call("PATCH", f"/tenants/{tenant_uuid}", data)
        return updated

    async def set_blocked(self, tenant_uuid: UUID, blocked: bool) -> None:
        await self._call("POST", f"/tenants/{tenant_uuid}/{'block' if blocked else 'unblock'}")

    async def delete_tenant(self, tenant_uuid: UUID) -> dict[str, Any]:
        return dict(await self._call("DELETE", f"/tenants/{tenant_uuid}") or {})

    async def reissue_admin_password(self, tenant_uuid: UUID) -> TenantAdminPassword:
        issued: TenantAdminPassword = await self._call(
            "POST", f"/tenants/{tenant_uuid}/admin-password"
        )
        return issued

    async def apps(self) -> list[dict[str, Any]]:
        return list(await self._call("GET", "/apps") or [])

    async def tenant_apps(self, tenant_uuid: UUID | str) -> list[TenantAppInfo]:
        return list(await self._call("GET", f"/tenants/{tenant_uuid}/apps") or [])

    async def enable_app(self, tenant_uuid: UUID | str, app_uuid: UUID | str, on: bool) -> None:
        await self._call("PUT", f"/tenants/{tenant_uuid}/apps/{app_uuid}", {"enabled": on})

    async def upsert_app(self, code: str, spec: Mapping[str, Any]) -> dict[str, Any]:
        return dict(await self._call("PUT", f"/catalog/apps/{code}", spec))


class TenantLifecycleApi:
    def __init__(self, client: OpsClient, system: str, stamp: OperatorStamp) -> None:
        self._client, self._system, self._stamp = client, system, stamp

    async def create(self, tenant_uuid: UUID, body: Mapping[str, Any]) -> dict[str, Any]:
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
        return self.registry.with_capability(capability)

    def user_center(self, stamp: OperatorStamp) -> UserCenterOpsApi:
        return UserCenterOpsApi(self._client, self.registry.user_center.code, stamp)

    def lifecycle(self, system: str, stamp: OperatorStamp) -> TenantLifecycleApi:
        return TenantLifecycleApi(self._client, system, stamp)
