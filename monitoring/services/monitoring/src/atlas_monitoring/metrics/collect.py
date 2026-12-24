"""到点跑 SQL，记下结果。

MetricStore   mon_metric 的读写：启用、停用、领活、记结果
CollectJob    每几秒看一次有没有到点的

★ 领活按行抢（FOR UPDATE SKIP LOCKED + 租约）：多副本时一段 SQL 同一时刻只有一个在跑。
★ 上一次还没跑完，这一次就跳过：下一次的时刻在领走时就排好了，不会越攒越多。
★ 没跑成不清掉上一次的结果：能不能接着用由 Snapshot.usable 按时间定。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID

from atlas_base import utcnow
from atlas_jobs import Job, JobContext, NoParams
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.session import Sessions
from ..errors import Invalid, MonitoringError
from ..settings import MonitoringSettings
from .analytics import AnalyticsDb
from .board import SnapshotBoard
from .model import Metric, MetricSpec, QueryResult, Row, Snapshot

__all__ = ["CollectJob", "MetricStore"]

logger = logging.getLogger(__name__)

#: 一次最多领几条、同时跑几条
BATCH = 20
PARALLEL = 4
#: 领走以后多久没有结果，就当那个副本死了
LEASE = timedelta(minutes=2)


class MetricStore:
    def __init__(self, sessions: Sessions, clock: Callable[[], datetime] = utcnow) -> None:
        self._sessions = sessions
        self._clock = clock

    async def enable(
        self,
        session: AsyncSession,
        config_uuid: UUID,
        *,
        name: str,
        version: int,
        spec: MetricSpec,
    ) -> None:
        """开始按这一版查。和发布在同一个事务里；马上就查第一次。"""
        row = await session.scalar(select(Metric).where(Metric.config_uuid == config_uuid))
        now = self._clock()
        if row is None:
            row = Metric(config_uuid=config_uuid, next_run_at=now)
            session.add(row)
        elif row.spec != spec.json():
            # 查的东西变了：上一版的结果对不上现在的列
            row.ok_at, row.rows, row.series = None, [], 0
        row.name, row.version, row.spec = name, version, spec.json()
        row.next_run_at, row.running_until, row.failures, row.error = now, None, 0, None

    @staticmethod
    async def disable(session: AsyncSession, config_uuid: UUID) -> None:
        await session.execute(delete(Metric).where(Metric.config_uuid == config_uuid))

    async def series_of_others(self, config_uuid: UUID | None) -> int:
        """别的配置一共占了多少条时间序列。"""
        stmt = select(func.coalesce(func.sum(Metric.series), 0))
        if config_uuid is not None:
            stmt = stmt.where(Metric.config_uuid != config_uuid)
        async with self._sessions() as s:
            return int(await s.scalar(stmt) or 0)

    async def of(self, config_uuids: list[UUID]) -> dict[UUID, Metric]:
        if not config_uuids:
            return {}
        async with self._sessions() as s:
            rows = await s.scalars(select(Metric).where(Metric.config_uuid.in_(config_uuids)))
            return {r.config_uuid: r for r in rows}

    async def claim(self, now: datetime) -> list[Metric]:
        async with self._sessions() as s, s.begin():
            rows = await s.scalars(
                select(Metric)
                .where(
                    Metric.next_run_at <= now,
                    or_(Metric.running_until.is_(None), Metric.running_until < now),
                )
                .order_by(Metric.next_run_at)
                .limit(BATCH)
                .with_for_update(skip_locked=True)
            )
            claimed = [*rows]
            for row in claimed:
                row.running_until = now + LEASE
                row.next_run_at = now + MetricSpec.read(row.spec).every
            return claimed

    async def succeed(self, metric: Metric, result: QueryResult, rows: list[Row]) -> None:
        await self._finish(
            metric,
            ok_at=self._clock(),
            failures=0,
            error=None,
            elapsed_ms=result.elapsed_ms,
            data_at=result.data_at,
            series=len(rows) * len(MetricSpec.read(metric.spec).values),
            rows=rows,
        )

    async def fail(self, metric: Metric, error: str) -> None:
        await self._finish(metric, failures=metric.failures + 1, error=error)

    async def _finish(self, metric: Metric, **values: object) -> None:
        async with self._sessions() as s, s.begin():
            # ★ 带上版本：跑到一半发布了新的一版，这次的结果就不要了
            await s.execute(
                update(Metric)
                .where(Metric.config_uuid == metric.config_uuid, Metric.version == metric.version)
                .values(running_until=None, last_run_at=self._clock(), **values)
            )

    async def snapshots(self) -> list[Snapshot]:
        """全部启用着的。条数有上限（总共最多几千条时间序列），一次读完。"""
        async with self._sessions() as s:
            return [m.snapshot() for m in await s.scalars(select(Metric).order_by(Metric.id))]


class CollectJob(Job):
    type = "monitoring.collect"
    description = "到点去分析库查数，结果放在指标端口上"

    def __init__(
        self,
        store: MetricStore,
        analytics: AnalyticsDb,
        board: SnapshotBoard,
        settings: MonitoringSettings,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._store = store
        self._analytics = analytics
        self._board = board
        self._settings = settings
        self._clock = clock

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        claimed = await self._store.claim(self._clock())
        gate = asyncio.Semaphore(PARALLEL)
        async with asyncio.TaskGroup() as group:
            # 逐个：每条配置是各自的一段 SQL，合不成一次；同时最多跑 PARALLEL 条
            for metric in claimed:
                group.create_task(self._collect(metric, gate))
        self._board.replace(await self._store.snapshots())

    async def _collect(self, metric: Metric, gate: asyncio.Semaphore) -> None:
        async with gate:
            spec = MetricSpec.read(metric.spec)
            try:
                result = await self._analytics.run(spec.query)
                rows = spec.shape(result)
                others = await self._store.series_of_others(metric.config_uuid)
                if others + len(rows) * len(spec.values) > self._settings.max_series:
                    raise Invalid(
                        "TOO_MANY_SERIES",
                        f"时间序列超过总上限 {self._settings.max_series:,} 条，"
                        "在 SQL 里只挑接近上限的",
                    )
            except MonitoringError as exc:
                logger.warning("告警配置「%s」没跑成：%s", metric.name, exc.message)
                await self._store.fail(metric, exc.message)
            except Exception:
                # 一条配置出意外，不能连累同一批里别的
                logger.exception("告警配置「%s」没跑成", metric.name)
                await self._store.fail(metric, "平台内部出错，请看日志")
            else:
                await self._store.succeed(metric, result, rows)
