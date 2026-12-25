"""ReportTenantLifecycle：报表平台对运营中心的企业契约（c4-model/report/code-ops.html）。

    创建   什么都不用准备：分析库由企业自己添加，新企业的报表管理员第一次进来时界面引导他先添加
    删除   由基类按 purge_order 在系统作用域里分批删本企业的行；每次返回删了多少、还剩多少，运营中心
           重复调到剩 0

★ 不清 Redis：里面只有会过期的缓存（取数结果默认 5 分钟，合并锁、名额更短），关闭前企业已经停用、
  没人再取数。要清就得 SCAN 出本企业的键，而 Redis 账号不给 SCAN（会列出别的服务的键名）。
★ 不碰企业自己的分析库；分析库的密码只以 KMS 密文存在 rp_connection 里，随行删掉；私有数据集在
  用户中心的数据对象和授权，随用户中心删企业一起删。
★ 不实现停用、恢复：企业状态只归用户中心。
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_opsapi import TenantLifecycle
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..connections.model import Connection
from ..dashboards.model import BoardFilter, Chart, Dashboard, DashboardStar
from ..datasets.model import Dataset, DatasetField, Metric
from ..db.base import Base

__all__ = ["ReportTenantLifecycle"]


class ReportTenantLifecycle(TenantLifecycle):
    #: 先删引用别人的，再删被引用的
    purge_order = (
        DashboardStar,
        BoardFilter,
        Chart,
        Dashboard,
        Metric,
        DatasetField,
        Dataset,
        Connection,
    )

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        super().__init__(sessions, base=Base)

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        return None
