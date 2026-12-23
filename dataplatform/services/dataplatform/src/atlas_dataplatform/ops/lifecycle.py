"""DataTenantLifecycle：数据平台对运营中心的企业契约。

    创建   给企业建发布库、登记到报表平台。运营中心里数据平台排在报表平台后面，那时报表平台已经
           有这个企业
    删除   先撤连接、删账号和发布库，再分批清原始库、加工库里它的行；最后由基类删 dp_outlet 那一行

★ 不实现停用、恢复：企业状态只归用户中心。停用的企业每天的批次照跑，恢复后数据是全的。
"""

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

#: 一次删除清几张表：一张表一条 DELETE，几个月的数据可能要几十秒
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
            raise Rejected(exc.message) from exc  # 已经关闭的企业：重做也一样

    async def delete_external(self, tenant_uuid: UUID, budget: int) -> PurgeReport:
        await self._outlets.close(tenant_uuid)
        tables, remaining = await self._outlets.purge(tenant_uuid, tables=TABLES_PER_CALL)
        return PurgeReport({f"starrocks.{t}": 1 for t in tables}, remaining)
