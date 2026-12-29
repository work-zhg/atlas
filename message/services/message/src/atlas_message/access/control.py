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
    UserInfo,
    identity_headers,
)

from ..errors import Forbidden, MessageError, NotFound, Unauthorized, Unavailable
from ..i18n import t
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
            raise Forbidden("SYSTEM_ONLY", t("access.systemOnly"))
        tenant = parse_tenant(headers.get("x-tenant-id"))
        if tenant is None:
            raise Unauthorized("TENANT_REQUIRED", t("access.tenantHeader"))
        TenantScope.bind(tenant)
        return SystemCaller(tenant, code, (headers.get("x-uid") or "").strip() or code)

    async def person(self, headers: Mapping[str, str]) -> Person:
        uid = (headers.get("x-uid") or "").strip()
        tenant = parse_tenant(headers.get("x-tenant-id"))
        if not uid or tenant is None:
            raise Unauthorized("NOT_LOGGED_IN", t("common.signInFirst"))
        client = self._uc.acting(identity_headers(self._settings.uc_app_code, tenant, uid))
        snap = await self._snapshots.of(client, uid, tenant)
        if snap.tenant != tenant:
            raise Unauthorized("TENANT_MISMATCH", t("access.tenantMismatch"))
        if snap.disabled:
            raise Unauthorized("ACCOUNT_DISABLED", t("common.accountDisabled"))
        if not snap.can_access:
            raise Forbidden("APP_FORBIDDEN", t("access.notEnabled"))
        TenantScope.bind(tenant)
        return Person(tenant, uid, snap.name, self._settings.manage_operation in snap.operations)

    async def phones(self, uids: Collection[str]) -> dict[str, str | None]:
        return await self._asking().phones(uids)

    def _asking(self) -> UserCenterClient:
        return self._uc.acting(identity_headers(self._settings.uc_app_code, TenantScope.require()))

    async def names(self, uids: Collection[str]) -> dict[str, str]:
        try:
            found = await self._asking().users(uids)
        except Unavailable:
            return {}
        return {uid: u["name"] for uid, u in found.items()}

    async def languages(self, uids: Collection[str]) -> dict[str, str]:
        try:
            found = await self._asking().users(uids)
        except Unavailable:
            return {}
        return {uid: u["locale"] for uid, u in found.items()}

    async def people(self, uids: Collection[str]) -> list[UserInfo]:
        return list((await self._asking().users(uids)).values())

    async def staff(self, q: str, *, page: int, size: int) -> tuple[list[UserInfo], int]:
        return await self._asking().users_page(q, page=page, size=size)

    async def dept_names(self) -> dict[str, str]:
        return {d["id"]: d["name"] for d in await self._asking().depts()}

    async def manager(self, headers: Mapping[str, str]) -> Person:
        person = await self.person(headers)
        if not person.manager:
            raise Forbidden("MANAGER_ONLY", t("access.managerOnly"))
        return person


def _error(fault: UserCenterFault) -> MessageError:
    match fault.kind:
        case Fault.UNAVAILABLE:
            return Unavailable("UC_UNAVAILABLE", t("access.ucUnavailable"))
        case Fault.NOT_FOUND:
            return NotFound("UC_NOT_FOUND", t("access.userMissing"))
        case Fault.APP_NOT_ENABLED:
            return Forbidden("APP_FORBIDDEN", fault.message)
    return MessageError("UC_REJECTED", fault.message)
