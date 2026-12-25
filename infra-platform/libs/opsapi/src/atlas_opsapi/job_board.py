from __future__ import annotations

from datetime import timedelta

import sqlalchemy as sa
from atlas_appconfig.db import affected
from atlas_jobs import STALE_AFTER_S, InstanceMetrics, InstanceReport
from pydantic import TypeAdapter
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .db import job_report_table as board

__all__ = ["DatabaseJobBoard"]

_JOBS = TypeAdapter(list[InstanceMetrics])
_STALE = timedelta(seconds=STALE_AFTER_S)


class DatabaseJobBoard:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def report(self, instance: str, jobs: list[InstanceMetrics]) -> None:
        values = {"jobs": _JOBS.dump_python(jobs, mode="json"), "reported_at": sa.func.now()}
        async with self._sessions() as s:
            mine = board.update().where(board.c.instance == instance).values(values)
            if not affected(await s.execute(mine)):
                await s.execute(board.insert().values(instance=instance, **values))
            await s.commit()
            await s.execute(board.delete().where(board.c.reported_at < sa.func.now() - _STALE))
            await s.commit()

    async def withdraw(self, instance: str) -> None:
        async with self._sessions() as s:
            await s.execute(board.delete().where(board.c.instance == instance))
            await s.commit()

    async def reports(self) -> list[InstanceReport]:
        async with self._sessions() as s:
            rows = await s.execute(
                sa.select(board.c.instance, board.c.reported_at, board.c.jobs)
                .where(board.c.reported_at >= sa.func.now() - _STALE)
                .order_by(board.c.instance)
            )
            return [
                InstanceReport(r.instance, r.reported_at, _JOBS.validate_python(r.jobs))
                for r in rows
            ]
