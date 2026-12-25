"""SchemaCheckJob：定时和分析库核对表结构（c4-model/report/code-datasets.html）。

atlas_jobs 的实例任务：每个副本每 10 分钟一轮。先用一条 UPDATE … SKIP LOCKED 把一小时没核对过的
数据集（每批 50 个）的核对时间推后、提交，再逐个进入所属企业去核对——不在事务里等外部的库，
副本多了也不重复核对，不用选主。抢活跨企业，用 atlas_tenancy 的系统作用域（TenantSweep）。

★ 只核对从表建的：指标库的数据集没有表结构。
★ 不看企业状态：停用的企业照常核对也无妨，它只读表结构、不出数。
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from atlas_jobs import Job, JobContext, NoParams
from atlas_tenancy import TenantSweep
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..params import Params
from .service import DatasetService

__all__ = ["SchemaCheckJob"]

logger = logging.getLogger(__name__)

BATCH = 50

# ★ 在系统作用域里只取 (数据集, 企业)；核对在各自企业里做
_CLAIM = text(
    """
    UPDATE rp_dataset SET schema_checked_at = now()
    WHERE id IN (
        SELECT id FROM rp_dataset
        WHERE source = 'table'
          AND (schema_checked_at IS NULL
               OR schema_checked_at < now() - make_interval(mins => :due))
        ORDER BY schema_checked_at NULLS FIRST
        LIMIT :batch FOR UPDATE SKIP LOCKED
    )
    RETURNING dataset_uuid, tenant_uuid
    """
)


class SchemaCheckJob(Job):
    type = "report.schema_check"
    description = "数据集表结构核对"

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        datasets: Callable[[AsyncSession], DatasetService],
        params: Callable[[], Awaitable[Params]],
    ) -> None:
        self._sessions = sessions
        self._datasets = datasets
        self._params = params

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        system = await self._params()

        async def fetch() -> list[tuple[UUID, UUID]]:
            async with self._sessions() as session:
                rows = (
                    await session.execute(
                        _CLAIM, {"due": system.schema_due_minutes, "batch": BATCH}
                    )
                ).all()
                await session.commit()
            return [(r[0], r[1]) for r in rows]

        async def handle(dataset_uuid: UUID) -> Any:
            async with self._sessions() as session:
                await self._datasets(session).check_schema(dataset_uuid, reason="定时")
                await session.commit()

        ok, failed = await TenantSweep.each(fetch, handle)
        if ok or failed:
            logger.info("表结构核对：%s 个，失败 %s 个", ok, failed)
