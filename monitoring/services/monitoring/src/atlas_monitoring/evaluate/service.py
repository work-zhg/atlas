from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime, timedelta
from uuid import UUID

from atlas_base import AppError, dump_text
from atlas_dataviews import (
    Asker,
    DataClock,
    GrantedPermit,
    ViewCatalog,
    ViewsBusy,
    ViewsUnreadable,
)
from atlas_jobs import Job, JobContext, NoParams
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import ColumnElement, and_, distinct, func, or_, select, update

from ..alerts import Alert, Judge, Telling, readings
from ..alerts.model import current_alerts
from ..db.session import Sessions
from ..i18n import t
from ..rules import Engine, Rule, RuleProgress, RuleState, Table, table_problems
from ..rules.engines import RuleQueries
from ..rules.live import LiveRule, live_rules
from ..rules.model import split_views
from ..settings import MonitoringSettings
from .board import EvaluationBoard

__all__ = ["EvaluateJob", "Evaluator"]

logger = logging.getLogger(__name__)

LEASE = timedelta(minutes=3)
LAGGING = timedelta(minutes=30)
KEEPS_FAILING = 3
BATCH = 100
BACKOFF = [timedelta(minutes=m) for m in (1, 2, 5, 10, 30)]

type PlatformTenant = Callable[[], Awaitable[UUID | None]]


class Evaluator:
    def __init__(
        self,
        sessions: Sessions,
        *,
        queries: RuleQueries,
        catalog: ViewCatalog,
        platform: PlatformTenant,
        settings: MonitoringSettings,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._queries = queries
        self._catalog = catalog
        self._platform = platform
        self._settings = settings
        self._telling = Telling(settings)
        self._clock = clock
        self._data = DataClock(catalog, timezone=lambda: settings.timezone, now=clock)
        self._blind = 0
        self.board = EvaluationBoard()

    async def run(self) -> None:
        with TenantScope.system(SystemReason.SWEEP):
            due = await self._due()
        gate = asyncio.Semaphore(self._settings.biz_query_parallel)
        async with asyncio.TaskGroup() as group:
            # 逐个：每条规则是各自的一句 SQL；同时查几条有上限
            for rule_uuid, tenant in due:
                group.create_task(self._gated(gate, rule_uuid, tenant))
        with TenantScope.system(SystemReason.SWEEP):
            await self._count_failing()

    async def _gated(self, gate: asyncio.Semaphore, rule_uuid: UUID, tenant: UUID) -> None:
        async with gate:
            try:
                with TenantScope.enter(tenant):
                    await self.evaluate(rule_uuid)
            except Exception:
                logger.exception("规则 %s 没算成", rule_uuid)

    async def _due(self) -> list[tuple[UUID, UUID]]:
        async with self._sessions() as s:
            combos = [*await s.scalars(select(RuleProgress.views).distinct())]
        if not combos:
            return []
        until = await self._untils(combos)
        self._blind = self._blind + 1 if until is None else 0
        now = self._clock()
        behind: list[ColumnElement[bool]] = [
            RuleProgress.failures > 0,
            RuleProgress.data_until.is_(None),
        ]
        behind += [
            and_(RuleProgress.views == views, RuleProgress.data_until < at)
            for views, at in (until or {}).items()
        ]
        async with self._sessions() as s:
            rows = await s.execute(
                select(RuleProgress.rule_uuid, RuleProgress.tenant_uuid)
                .where(
                    or_(*behind),
                    or_(RuleProgress.next_try_at.is_(None), RuleProgress.next_try_at <= now),
                    or_(RuleProgress.leased_until.is_(None), RuleProgress.leased_until <= now),
                )
                .order_by(RuleProgress.evaluated_at.asc().nulls_first(), RuleProgress.id)
                .limit(BATCH)
            )
            return [(rule, tenant) for rule, tenant in rows]

    async def _untils(self, combos: list[str]) -> dict[str, datetime] | None:
        try:
            fresh = await self._catalog.freshness()
        except ViewsUnreadable as exc:
            logger.warning("问不到数据更新到什么时候：%s", exc.message)
            return None
        out = {}
        for views in combos:
            names = split_views(views)
            if names and names <= fresh.keys():
                out[views] = self._data.aware(min(fresh[n].until for n in names))
        return out

    async def _count_failing(self) -> None:
        now = self._clock()
        late = and_(RuleProgress.failures == 0, RuleProgress.evaluated_at < now - LAGGING)
        async with self._sessions() as s:
            combos = [*await s.scalars(select(RuleProgress.views).where(late).distinct())]
            until = await self._untils(combos) if combos else {}
            behind = [
                and_(late, RuleProgress.views == views, RuleProgress.data_until < at)
                for views, at in (until or {}).items()
            ]
            if self._blind >= KEEPS_FAILING:
                behind.append(RuleProgress.id.is_not(None))
            failing = await s.scalar(
                select(func.count(distinct(RuleProgress.tenant_uuid))).where(
                    or_(RuleProgress.failures >= KEEPS_FAILING, *behind)
                )
            )
        self.board.replace(failing or 0)

    async def evaluate(self, rule_uuid: UUID) -> bool:
        progress = await self._claim(rule_uuid)
        if progress is None:
            return False
        try:
            async with self._sessions() as s:
                live = (await live_rules(s, [rule_uuid])).get(rule_uuid)
            if live is None or not live.on:
                await self._save(rule_uuid, leased_until=None)
                return False
            table = await self._table(live)
        except ViewsBusy:
            await self._save(rule_uuid, leased_until=None)
            return False
        except AppError as exc:
            logger.warning("规则 %s 没算成：%s", rule_uuid, exc.message)
            await self._failed(progress, exc.message)
            return False
        except Exception:
            await self._failed(progress, t("system.internal"))
            raise
        until = self._data.aware(table.until) if table.until else self._clock()
        if progress.data_until is None or until >= progress.data_until:
            await self._apply(live, table, until)
        else:
            until = progress.data_until
        await self._save(
            rule_uuid,
            leased_until=None,
            data_until=until,
            evaluated_at=self._clock(),
            failures=0,
            next_try_at=None,
            error=None,
            error_text=None,
        )
        return True

    async def _table(self, live: LiveRule) -> Table:
        tenant = live.tenant_uuid
        asker = Asker(tenant, None, platform=await self._platform() == tenant)
        return await self._queries.sql(live.definition.query, asker, GrantedPermit())

    async def _claim(self, rule_uuid: UUID) -> RuleProgress | None:
        now = self._clock()
        async with self._sessions() as s, s.begin():
            found: RuleProgress | None = await s.scalar(
                select(RuleProgress)
                .where(
                    RuleProgress.rule_uuid == rule_uuid,
                    or_(RuleProgress.leased_until.is_(None), RuleProgress.leased_until <= now),
                )
                .with_for_update(skip_locked=True)
            )
            if found is not None:
                found.leased_until = now + LEASE
        return found

    async def _save(self, rule_uuid: UUID, **values: object) -> None:
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(RuleProgress).where(RuleProgress.rule_uuid == rule_uuid).values(**values)
            )

    async def _failed(self, progress: RuleProgress, why: str) -> None:
        failures = progress.failures + 1
        values: Mapping[str, object] = {
            "leased_until": None,
            "failures": failures,
            "next_try_at": self._clock() + BACKOFF[min(failures, len(BACKOFF)) - 1],
            "error": str(why),
            "error_text": dump_text(why),
        }
        await self._save(progress.rule_uuid, **values)

    async def _apply(self, live: LiveRule, table: Table, until: datetime) -> None:
        now = self._clock()
        async with self._sessions() as s, s.begin():
            rule = await s.scalar(
                select(Rule).where(Rule.rule_uuid == live.rule_uuid).with_for_update()
            )
            stopped = rule is None or rule.state != RuleState.ON.value
            if rule is None or stopped or rule.live_version != live.version:
                return
            wrong = next(table_problems(table, self._settings.biz_max_objects, promql=False), None)
            rule.problem = t("rule.notJudged", why=wrong.message) if wrong else None
            if wrong is not None:
                return
            alerts: list[Alert] = [*await s.scalars(current_alerts(live.rule_uuid, now))]
            moves = Judge(live, Engine.SQL, now, until).step(readings(live, table), alerts)
            for alert in moves.all:
                self._telling.plan(alert, live.definition, now)
            s.add_all(moves.opened)


class EvaluateJob(Job):
    type = "monitoring.evaluate"
    description = t("job.evaluate")

    def __init__(self, evaluator: Evaluator) -> None:
        self._evaluator = evaluator

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._evaluator.run()
