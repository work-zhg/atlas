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
