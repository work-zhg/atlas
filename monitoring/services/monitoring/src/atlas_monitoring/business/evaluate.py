from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from atlas_base import dump_text
from atlas_jobs import Job, JobContext, NoParams
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.session import Sessions
from ..errors import MonitoringError
from ..i18n import t
from ..settings import MonitoringSettings
from .board import EvaluationBoard
from .catalog import Catalog, CatalogBook, Found
from .definition import RuleDef
from .freshness import Freshness
from .hours import allowed_from
from .judging import Judge
from .measuring import Reading, picked, read_totals, readings
from .model import BizAlert, Rule, RuleState, RuleVersion, Source
from .query import FRESHNESS, READ_MAX, Slice, totals
from .sources import SourceService
from .telling import due
from .warehouse import TenantReader, TenantWarehouse, Unreadable

__all__ = ["EvaluateJob", "Evaluator", "LiveRule", "live_rules", "slice_of"]

logger = logging.getLogger(__name__)

LEASE = timedelta(minutes=2)
PROBE_EVERY = timedelta(minutes=1)
PROBE_TRIES = 3
BATCH = 50
BACKOFF = [timedelta(minutes=m) for m in (1, 2, 5, 10, 30)]


@dataclass(frozen=True)
class LiveRule:
    rule_uuid: UUID
    category: str
    version: int
    definition: RuleDef


@dataclass(frozen=True)
class _Read:
    live: LiveRule
    found: Found
    day: date
    readings: list[Reading] | None
    problem: str | None


def slice_of(d: RuleDef, found: Found) -> Slice:
    group = found.table.dimension(d.group) if d.group else None
    within = found.table.dimension(d.within) if d.within else None
    return Slice(found.table, group, within, picked(d.only) if within else ())


async def live_rules(
    session: AsyncSession, rule_uuids: Sequence[UUID] | None = None
) -> list[LiveRule]:
    stmt = (
        select(Rule.rule_uuid, Rule.category, RuleVersion.version, RuleVersion.definition)
        .join(
            RuleVersion,
            (RuleVersion.rule_uuid == Rule.rule_uuid) & (RuleVersion.version == Rule.live_version),
        )
        .order_by(Rule.id)
    )
    if rule_uuids is None:
        stmt = stmt.where(Rule.state == RuleState.ON.value)
    else:
        stmt = stmt.where(Rule.rule_uuid.in_(rule_uuids))
    rows = await session.execute(stmt)
    return [LiveRule(u, c, v, RuleDef.model_validate(d)) for u, c, v, d in rows]


class Evaluator:
    def __init__(
        self,
        sessions: Sessions,
        *,
        sources: SourceService,
        catalogs: CatalogBook,
        warehouse: TenantWarehouse,
        settings: MonitoringSettings,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._sources = sources
        self._catalogs = catalogs
        self._warehouse = warehouse
        self._settings = settings
        self._clock = clock
        self._probed: dict[str, tuple[datetime, Freshness]] = {}
        self.board = EvaluationBoard()

    async def run(self) -> None:
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as s:
                providers = [*await s.scalars(select(Source.provider).distinct())]
        # 逐个：给数据的系统，现在只有数据平台一个
        for provider in providers:
            await self._run_all(provider)
        await self._count_failing()

    async def _run_all(self, provider: str) -> None:
        catalog = await self._catalogs.of(provider)
        fresh = await self._probe(provider, catalog)
        waiting = await self._waiting(provider, fresh)
        gate = asyncio.Semaphore(self._settings.biz_query_parallel)
        async with asyncio.TaskGroup() as group:
            # 逐个：每家企业用自己的账号查自己的库；同时算几家有上限
            for tenant in waiting:
                group.create_task(self._gated(gate, tenant, fresh))

    async def _gated(self, gate: asyncio.Semaphore, tenant: UUID, fresh: Freshness | None) -> None:
        async with gate:
            try:
                with TenantScope.enter(tenant):
                    await self.evaluate(fresh)
            except Exception:
                logger.exception("企业 %s 的业务告警没算成", tenant)

    async def _probe(self, provider: str, catalog: Catalog) -> Freshness | None:
        now = self._clock()
        known = self._probed.get(provider)
        if known is not None and now < known[0] + PROBE_EVERY:
            return known[1]
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as s:
                rows = await s.scalars(
                    select(Source)
                    .where(Source.provider == provider)
                    .order_by(Source.failures, Source.id)
                    .limit(PROBE_TRIES)
                )
                candidates = [*rows]
        # 逐个：数据更新到哪天各家看到的都一样，问到一家就停，最多问三家
        for source in candidates:
            try:
                async with self._warehouse.open(await self._sources.login(source)) as db:
                    fresh = await _freshness(db, catalog)
            except MonitoringError as exc:
                logger.warning("问不到分析库的更新情况：%s", _cause(exc))
                with TenantScope.enter(source.tenant_uuid):
                    await self._save(**self._failure(source, _cause(exc)))
                continue
            self._probed[provider] = (now, fresh)
            return fresh
        return None

    async def _waiting(self, provider: str, fresh: Freshness | None) -> list[UUID]:
        now = self._clock()
        behind = or_(Source.seen_revision != Source.rules_revision, Source.failures > 0)
        if fresh is not None:
            stale = or_(Source.data_version.is_(None), Source.data_version != fresh.version)
            behind = or_(behind, stale)
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as s:
                rows = await s.scalars(
                    select(Source.tenant_uuid)
                    .where(
                        Source.provider == provider,
                        behind,
                        or_(Source.next_try_at.is_(None), Source.next_try_at <= now),
                        or_(Source.leased_until.is_(None), Source.leased_until <= now),
                    )
                    .order_by(Source.evaluated_at.asc().nulls_first(), Source.id)
                    .limit(BATCH)
                )
                return [*rows]

    async def _count_failing(self) -> None:
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as s:
                rows = await s.scalars(select(Source.failures).where(Source.failures > 0))
                self.board.replace([*rows])

    async def evaluate(self, fresh: Freshness | None = None) -> bool:
        source = await self._claim(fresh)
        if source is None:
            return False
        try:
            async with self._sessions() as s:
                lives = await live_rules(s)
            if lives or fresh is None:
                fresh = await self._read_and_apply(source, lives)
        except MonitoringError as exc:
            logger.warning("企业 %s 的业务告警没算成：%s", source.tenant_uuid, _cause(exc))
            await self._save(leased_until=None, **self._failure(source, _cause(exc)))
            return False
        except Exception:
            why = t("system.internal")
            await self._save(leased_until=None, **self._failure(source, why))
            raise
        await self._save(
            leased_until=None,
            data_version=fresh.version,
            data_dates=fresh.saved(source.data_dates),
            seen_revision=source.rules_revision,
            evaluated_at=self._clock(),
            failures=0,
            next_try_at=None,
            error=None,
            error_text=None,
        )
        return True

    async def _claim(self, fresh: Freshness | None) -> Source | None:
        now = self._clock()
        async with self._sessions() as s, s.begin():
            source = await s.scalar(select(Source).with_for_update())
            if source is None or (source.leased_until is not None and source.leased_until > now):
                return None
            done = source.seen_revision == source.rules_revision and not source.failures
            if fresh is not None and done and source.data_version == fresh.version:
                return None
            source.leased_until = now + LEASE
            return source

    async def _save(self, **values: object) -> None:
        async with self._sessions() as s, s.begin():
            await s.execute(update(Source).values(**values))

    def _failure(self, source: Source, why: str) -> dict[str, object]:
        failures = source.failures + 1
        wait = BACKOFF[min(failures, len(BACKOFF)) - 1]
        return {
            "failures": failures,
            "next_try_at": self._clock() + wait,
            "error": str(why),
            "error_text": dump_text(why),
        }

    async def _read_and_apply(self, source: Source, lives: Sequence[LiveRule]) -> Freshness:
        catalog = await self._catalogs.of(source.provider)
        async with self._warehouse.open(await self._sources.login(source)) as db:
            fresh = await _freshness(db, catalog)
            found = await self._read(db, catalog, lives, fresh)
        known = {name: date.fromisoformat(day) for name, day in source.data_dates.items()}
        # 逐个：每条规则一个事务，锁着规则改它的告警；一家企业的规则数有上限
        for one in found:
            if one.day >= known.get(one.found.table.table, one.day):
                await self._apply(one)
        await self._mark_gone([x for x in lives if catalog.find(x.definition.metric) is None])
        return fresh

    async def _read(
        self, db: TenantReader, catalog: Catalog, lives: Sequence[LiveRule], fresh: Freshness
    ) -> list[_Read]:
        same: dict[tuple[object, ...], list[tuple[LiveRule, Found]]] = defaultdict(list)
        for live in lives:
            found = catalog.find(live.definition.metric)
            if found is not None and fresh.day(found.table.table) is not None:
                same[slice_of(live.definition, found).key].append((live, found))
        reads: list[_Read] = []
        # 逐个：盯同一份数的规则已经合成一次查询，剩下的分组、筛选各不相同，合不成一条
        for members in same.values():
            live, found = members[0]
            piece, day = slice_of(live.definition, found), fresh.day(found.table.table)
            assert day is not None
            columns = sorted({c for _, f in members for c in f.metric.columns})
            rows = await db.rows(totals(piece, columns, day))
            if len(rows) > READ_MAX:
                too_many = self._too_many(len(rows))
                reads += [_Read(one, where, day, None, too_many) for one, where in members]
                continue
            sums = read_totals(piece, columns, rows)
            for one, where in members:
                values = readings(one.definition, where.metric, sums)
                reads.append(_Read(one, where, day, values, self._too_many(len(values))))
        return reads

    def _too_many(self, count: int) -> str | None:
        most = self._settings.biz_max_objects
        if count > READ_MAX:
            return t("business.farTooMany", most=most)
        return t("business.tooManyNow", count=count, most=most) if count > most else None

    async def _mark_gone(self, lives: Sequence[LiveRule]) -> None:
        if not lives:
            return
        why = t("business.metricGone")
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(Rule)
                .where(Rule.rule_uuid.in_([x.rule_uuid for x in lives]))
                .values(trouble=str(why), trouble_text=dump_text(why))
            )

    async def _apply(self, read: _Read) -> None:
        live, now = read.live, self._clock()
        async with self._sessions() as s, s.begin():
            rule = await s.scalar(
                select(Rule).where(Rule.rule_uuid == live.rule_uuid).with_for_update()
            )
            stopped = rule is None or rule.state != RuleState.ON.value
            if rule is None or stopped or rule.live_version != live.version:
                return
            rule.problem = read.problem
            if read.readings is None:
                return
            rule.objects = len(read.readings)
            alerts = await s.scalars(
                select(BizAlert).where(
                    BizAlert.rule_uuid == live.rule_uuid, BizAlert.open_key.is_not(None)
                )
            )
            judge = Judge(live.rule_uuid, live.category, live.definition, read.found, read.day, now)
            moves = judge.step(read.readings, [*alerts], self._settings.biz_max_objects)
            for alert in (*moves.kept, *moves.ended, *moves.opened):
                self._plan_telling(alert, live.definition, now)
            await s.flush()
            s.add_all(moves.opened)

    def _plan_telling(self, alert: BizAlert, d: RuleDef, now: datetime) -> None:
        telling = due(alert, d, now) is not None
        alert.tell_at = allowed_from(now, d.window, self._settings) if telling else None


async def _freshness(db: TenantReader, catalog: Catalog) -> Freshness:
    return Freshness.read(await db.rows(FRESHNESS)).within(catalog.names)


def _cause(exc: MonitoringError) -> str:
    return exc.cause if isinstance(exc, Unreadable) else exc.message


class EvaluateJob(Job):
    type = "monitoring.business-evaluate"
    description = t("job.evaluateBusiness")

    def __init__(self, evaluator: Evaluator) -> None:
        self._evaluator = evaluator

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._evaluator.run()
