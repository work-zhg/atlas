from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_opsapi import Rejected, TenantLifecycle
from atlas_tenancy import PurgeReport

from ..db.base import Base
from ..db.session import Sessions
from ..errors import Conflict
from ..outlet import Outlet, OutletService

__all__ = ["DataTenantLifecycle"]

TABLES_PER_CALL = 3


class DataTenantLifecycle(TenantLifecycle):
    purge_order = (Outlet,)

    def __init__(self, sessions: Sessions, outlets: OutletService) -> None:
        super().__init__(sessions, base=Base)
        self._outlets = outlets

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        try:
            await self._outlets.open(tenant_uuid)
        except Conflict as exc:
            raise Rejected(exc.message) from exc

    async def delete_external(self, tenant_uuid: UUID, budget: int) -> PurgeReport:
        await self._outlets.close(tenant_uuid)
        tables, remaining = await self._outlets.purge(tenant_uuid, tables=TABLES_PER_CALL)
        return PurgeReport({f"starrocks.{t}": 1 for t in tables}, remaining)
