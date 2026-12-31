from __future__ import annotations

import time
from collections.abc import Mapping
from uuid import UUID

from atlas_tenancy import parse_tenant

from ..errors import Forbidden, Unauthorized
from ..i18n import t
from .caller import Caller, DatasetRef, GrantSnapshot
from .usercenter import UserCenterGateway

__all__ = ["AccessControl", "NoDataPermission", "whom_to_ask"]


class NoDataPermission(Forbidden):
    def __init__(self, dataset_name: str, ask: list[str]) -> None:
        super().__init__(
            "NO_DATA_PERMISSION",
            whom_to_ask(ask),
            dataset=dataset_name,
            ask=ask,
        )


def whom_to_ask(ask: list[str]) -> str:
    if ask:
        return t("access.askPeople", people=ask[:3])
    return t("access.askAdmin")


class AccessControl:
    def __init__(self, uc: UserCenterGateway, *, ttl: float) -> None:
        self.uc = uc
        self._ttl = ttl
        self._cache: dict[tuple[str, UUID], tuple[float, GrantSnapshot]] = {}

    async def caller(self, headers: Mapping[str, str]) -> Caller:
        operator = (headers.get("x-uid") or "").strip()
        auth_uid = (headers.get("x-auth-uid") or "").strip() or operator
        tenant = parse_tenant(headers.get("x-tenant-id"))
        if not operator or tenant is None:
            raise Unauthorized("NOT_LOGGED_IN", t("common.signInFirst"))
        snap = await self._snapshot(auth_uid, tenant)
        if not snap.can_access:
            raise Forbidden("APP_FORBIDDEN", t("access.noApp"))
        return Caller(tenant, auth_uid, operator, snap)

    async def _snapshot(self, uid: str, tenant: UUID) -> GrantSnapshot:
        hit = self._cache.get((uid, tenant))
        if hit and hit[0] > time.monotonic():
            return hit[1]
        snap = await self.uc.snapshot(uid, tenant)
        if len(self._cache) > 10_000:
            self._cache.clear()
        self._cache[(uid, tenant)] = (time.monotonic() + self._ttl, snap)
        return snap

    def forget(self, uid: str, tenant: UUID) -> None:
        self._cache.pop((uid, tenant), None)

    @staticmethod
    def require_manager(caller: Caller) -> None:
        if not caller.manager:
            raise Forbidden("MANAGER_ONLY", t("access.managerOnly"))

    @staticmethod
    def require_platform(caller: Caller) -> None:
        if not caller.platform:
            raise Forbidden("PLATFORM_ONLY", t("access.platformOnly"))

    async def can_read(self, caller: Caller, ref: DatasetRef) -> None:
        if caller.readable(ref):
            return
        self.forget(caller.auth_uid, caller.tenant_uuid)
        fresh = await self._snapshot(caller.auth_uid, caller.tenant_uuid)
        if fresh.readable(ref):
            return
        ask = await self.owners(caller, [ref.dataset_uuid])
        raise NoDataPermission(ref.name, ask.get(ref.dataset_uuid, []))

    async def at_platform(self, caller: Caller) -> bool:
        return caller.platform or await self.uc.company.find() == caller.tenant_uuid

    async def owners(self, caller: Caller, datasets: list[UUID]) -> dict[UUID, list[str]]:
        return await self.uc.owners(caller.tenant_uuid, datasets)

    async def register(self, caller: Caller, dataset_uuid: UUID, name: str) -> None:
        await self.uc.register(
            caller.tenant_uuid, caller.operator_uid, dataset_uuid, name, caller.operator_uid
        )
        self.forget(caller.auth_uid, caller.tenant_uuid)

    async def rename(self, caller: Caller, dataset_uuid: UUID, name: str) -> None:
        await self.uc.rename(caller.tenant_uuid, dataset_uuid, name)

    async def unregister(self, caller: Caller, dataset_uuid: UUID) -> None:
        await self.uc.unregister(caller.tenant_uuid, dataset_uuid)
        self.forget(caller.auth_uid, caller.tenant_uuid)

    async def names(self, caller: Caller, uids: list[str]) -> dict[str, str]:
        return await self.uc.names(caller.tenant_uuid, uids)
