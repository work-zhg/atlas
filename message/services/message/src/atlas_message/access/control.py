from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from uuid import UUID

import httpx
from atlas_tenancy import TenantScope, parse_tenant
from atlas_ucclient import (
    Fault,
    Snapshots,
    UserCenterClient,
    UserCenterFault,
    identity_headers,
)

from ..errors import Forbidden, MessageError, NotFound, Unauthorized, Unavailable
from ..settings import MessageSettings
from .systems import SystemRegistry

__all__ = ["AccessControl", "Person", "SystemCaller"]


@dataclass(frozen=True)
class SystemCaller:
    tenant_uuid: UUID
    code: str
    uid: str


@dataclass(frozen=True)
class Person:
    tenant_uuid: UUID
    uid: str
    name: str
    manager: bool


class AccessControl:
    def __init__(
        self,
        settings: MessageSettings,
        systems: SystemRegistry,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._systems = systems
        self._uc = UserCenterClient(
            settings.uc_base_url, app_name="消息服务", to_error=_error, transport=transport
        )
        self._snapshots = Snapshots(settings.authz_ttl_s)

    async def aclose(self) -> None:
        await self._uc.aclose()

    def system(self, headers: Mapping[str, str]) -> SystemCaller:
        code = (headers.get("x-caller-app") or "").strip()
        if self._systems.find(code) is None:
            raise Forbidden("SYSTEM_ONLY", "只有接入的系统能调这个接口")
        tenant = parse_tenant(headers.get("x-tenant-id"))
        if tenant is None:
            raise Unauthorized("TENANT_REQUIRED", "请求头里要写 X-Tenant-Id")
        TenantScope.bind(tenant)
        return SystemCaller(tenant, code, (headers.get("x-uid") or "").strip() or code)

    async def person(self, headers: Mapping[str, str]) -> Person:
        uid = (headers.get("x-uid") or "").strip()
        tenant = parse_tenant(headers.get("x-tenant-id"))
        if not uid or tenant is None:
            raise Unauthorized("NOT_LOGGED_IN", "请先登录")
        client = self._uc.acting(identity_headers(self._settings.uc_app_code, tenant, uid))
        snap = await self._snapshots.of(client, uid, tenant)
        if snap.tenant != tenant:
            raise Unauthorized("TENANT_MISMATCH", "请求头里的企业和用户所属的不一致")
        if snap.disabled:
            raise Unauthorized("ACCOUNT_DISABLED", "账号已停用")
        if not snap.can_access:
            raise Forbidden(
                "APP_FORBIDDEN", "你还没有使用「消息服务」的权限：请管理员在用户中心给你开通"
            )
        TenantScope.bind(tenant)
        return Person(tenant, uid, snap.name, self._settings.manage_operation in snap.operations)

    async def phones(self, uids: Collection[str]) -> dict[str, str | None]:
        headers = identity_headers(self._settings.uc_app_code, TenantScope.require())
        return await self._uc.acting(headers).phones(uids)

    async def manager(self, headers: Mapping[str, str]) -> Person:
        person = await self.person(headers)
        if not person.manager:
            raise Forbidden("MANAGER_ONLY", "只有有「消息管理」权限的人能做")
        return person


def _error(fault: UserCenterFault) -> MessageError:
    match fault.kind:
        case Fault.UNAVAILABLE:
            return Unavailable("UC_UNAVAILABLE", "用户中心暂时不可用，请稍后重试")
        case Fault.NOT_FOUND:
            return NotFound("UC_NOT_FOUND", "用户中心里没有这个人")
        case Fault.APP_NOT_ENABLED:
            return Forbidden("APP_FORBIDDEN", fault.message)
    return MessageError("UC_REJECTED", fault.message)
