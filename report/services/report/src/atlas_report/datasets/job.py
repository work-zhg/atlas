from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from atlas_jobs import Job, JobContext, NoParams
from atlas_tenancy import TenantSweep
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..i18n import t
from ..params import Params
from .service import DatasetService

__all__ = ["SchemaCheckJob"]

logger = logging.getLogger(__name__)

BATCH = 50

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
    description = t("job.schemaCheck")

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
