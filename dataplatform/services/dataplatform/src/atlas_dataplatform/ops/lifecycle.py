from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_opsapi import Rejected, TenantLifecycle
from atlas_tenancy import PurgeReport

from ..db.base import Base
from ..db.session import Sessions
from ..errors import Conflict
from ..views import RetiredOutlet, RetiredOutlets, ViewRegistration, ViewService

__all__ = ["DataTenantLifecycle"]

TABLES_PER_CALL = 3


class DataTenantLifecycle(TenantLifecycle):
    purge_order = (ViewRegistration, RetiredOutlet)

    def __init__(self, sessions: Sessions, views: ViewService, retired: RetiredOutlets) -> None:
        super().__init__(sessions, base=Base)
        self._views = views
        self._retired = retired

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        try:
            await self._views.open(tenant_uuid)
        except Conflict as exc:
            raise Rejected(exc.message) from exc

    async def delete_external(self, tenant_uuid: UUID, budget: int) -> PurgeReport:
        await self._views.close(tenant_uuid)
        await self._retired.drop(tenant_uuid)
        tables, remaining = await self._views.purge(tenant_uuid, tables=TABLES_PER_CALL)
        return PurgeReport({f"starrocks.{t}": 1 for t in tables}, remaining)
