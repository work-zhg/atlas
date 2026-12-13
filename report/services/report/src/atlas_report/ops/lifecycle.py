"""ReportTenantLifecycle：报表平台对运营中心的企业契约（c4-model/report/code-ops.html）。

    创建   什么都不用准备：分析库由企业自己添加，新企业的报表管理员第一次进来时界面引导他先添加
    删除   先清 Redis 里本企业的键（取数结果、合并锁、同时查询槽位），再由基类按 purge_order 在系统
           作用域里分批删本企业的行；每次返回删了多少、还剩多少，运营中心重复调到剩 0

★ 不碰企业自己的分析库；分析库的密码只以 KMS 密文存在 rp_connection 里，随行删掉；私有数据集在
  用户中心的数据对象和授权，随用户中心删企业一起删。
★ 不实现停用、恢复：企业状态只归用户中心。
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from atlas_opsapi import TenantLifecycle
from atlas_redis import RedisClient
from atlas_tenancy import PurgeReport
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..connections.model import Connection
from ..dashboards.model import BoardFilter, Chart, Dashboard, DashboardStar
from ..datasets.model import Dataset, DatasetField, DatasetMetric
from ..db.base import Base

__all__ = ["ReportTenantLifecycle", "tenant_prefix"]

logger = logging.getLogger(__name__)


def tenant_prefix(service: str, tenant_uuid: UUID) -> str:
    """一个企业在 Redis 里全部键的前缀（atlas_redis 的 KeySpace：atlas:{服务}:t:{企业}:…）。"""
    return f"atlas:{service}:t:{tenant_uuid}:"


class ReportTenantLifecycle(TenantLifecycle):
    #: 先删引用别人的，再删被引用的
    purge_order = (
        DashboardStar,
        BoardFilter,
        Chart,
        Dashboard,
        DatasetMetric,
        DatasetField,
        Dataset,
        Connection,
    )

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        *,
        redis: RedisClient | None,
        service: str,
    ) -> None:
        super().__init__(sessions, base=Base)
        self._redis = redis
        self._service = service

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        return None

    async def delete_external(self, tenant_uuid: UUID, budget: int) -> PurgeReport:
        """清本企业的缓存键；每次最多 budget 个，没清完 remaining = True。"""
        report = PurgeReport()
        if self._redis is None:
            return report
        match = tenant_prefix(self._service, tenant_uuid) + "*"
        batch: list[str] = []
        gone = 0
        async for key in self._redis.scan_iter(match=match, count=500):
            batch.append(key if isinstance(key, str) else key.decode())
            if len(batch) >= 500:
                gone += await self._delete(batch)
                batch = []
            if gone >= budget:
                report.remaining = True
                break
        if batch:
            gone += await self._delete(batch)
        if gone:
            report.deleted["redis"] = gone
            logger.info("删企业 %s：清掉 %s 个缓存键", tenant_uuid, gone)
        return report

    async def _delete(self, keys: list[str]) -> int:
        assert self._redis is not None
        return int(await self._redis.delete(*keys, key_pattern=f"atlas:{self._service}:t:*") or 0)
