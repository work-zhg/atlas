"""定时任务的状态板，建在宿主的库里（c4-model/infra-platform/code-jobs.html 的 JobBoard）。

每个实例一行，定期盖掉自己那行。放库里而不是 Redis：有的宿主（MCP 网关）不连 Redis，库都有。

★ 时间一律用数据库的钟：各实例的钟有偏差，用自己的钟会把别人的行当成过期。
"""

from __future__ import annotations

from datetime import timedelta

import sqlalchemy as sa
from atlas_appconfig.db import affected
from atlas_jobs import STALE_AFTER_S, InstanceMetrics, InstanceReport
from pydantic import TypeAdapter
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .db import job_report_table as board

__all__ = ["DatabaseJobBoard"]

#: 滚动发布时两个版本的行会同时在：多出来的字段忽略，缺的取默认值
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
            # ★ 先提交自己那行再清别人的：放在一个事务里，两个实例同时清会互相等
            await s.commit()
            await s.execute(board.delete().where(board.c.reported_at < sa.func.now() - _STALE))
            await s.commit()

    async def withdraw(self, instance: str) -> None:
        async with self._sessions() as s:
            await s.execute(board.delete().where(board.c.instance == instance))
            await s.commit()

    async def reports(self) -> list[InstanceReport]:
        """一个实例一行，个数就是副本数，不分页。"""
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
