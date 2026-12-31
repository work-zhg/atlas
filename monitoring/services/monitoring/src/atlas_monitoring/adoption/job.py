from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from atlas_base import AppError
from atlas_dataviews import Asker, GrantedPermit, ViewsBusy, ViewsUnreadable
from atlas_jobs import Job, JobContext, NoParams
from atlas_tenancy import TenantScope, TenantSweep
from atlas_ucclient import PlatformCompany
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..alerts import Alert, readings
from ..authoring.builtin import BUILTIN_WORDS
from ..authoring.seeding import BuiltinSeeding, free_name
from ..db.session import Sessions
from ..errors import MonitoringError
from ..i18n import t
from ..notify import Channel, ChannelKind
from ..notify.channels import add_fixed
from ..release import RuleChecker, render
from ..rules import Engine, Level, Rule, RuleDef, RuleProgress, RuleState, Table
from ..rules.engines import RuleQueries
from ..rules.live import LiveRule
from ..rules.model import views_text
from ..rules.versions import Author, Edition, put_live
from .convert import Unconvertible, from_metric, from_platform, old_about, old_object_key
from .old import (
    OldCatalogue,
    OldChannel,
    OldConfig,
    OldConfigVersion,
    OldRule,
    OldRuleVersion,
)

__all__ = ["AdoptJob", "Adoption"]

logger = logging.getLogger(__name__)

ALERTS_AT_ONCE = 500
CLOSE = 0.011


@dataclass(frozen=True)
class _Old:
    row: OldRule
    live: dict[str, Any] | None


class Adoption:
    def __init__(
        self,
        sessions: Sessions,
        *,
        platform: PlatformCompany,
        seeding: BuiltinSeeding,
        queries: RuleQueries,
        checker: RuleChecker,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._platform = platform
        self._seeding = seeding
        self._queries = queries
        self._checker = checker
        self._clock = clock

    async def run(self) -> bool:
        tenant = await self._platform.find()
        changed = False
        if tenant is not None:
            with TenantScope.enter(tenant):
                try:
                    loud = await self._channels()
                except IntegrityError:
                    logger.info("另一个副本正在换通知渠道")
                    return False
            changed = await self._seeding.ensure(loud)
            with TenantScope.enter(tenant):
                changed = await self._configs() or changed
        await TenantSweep.each(self._waiting, self._rules)
        return changed

    async def _channels(self) -> Mapping[Level, list[UUID]]:
        async with self._sessions() as s, s.begin():
            await add_fixed(s)
            old = [*await s.scalars(select(OldChannel).where(OldChannel.fixed.is_(False)))]
            taken = {*await s.scalars(select(Channel.name))}
            for row in (r for r in old if r.adopted_at is None):
                s.add(
                    Channel(
                        channel_uuid=row.channel_uuid,
                        name=free_name(row.name, taken),
                        kind=ChannelKind(row.kind).value,
                        bot_uuid=row.bot_uuid,
                        people=row.people,
                        addresses=row.addresses,
                        locale=row.locale,
                        updated_by=t("builtin.author"),
                    )
                )
                row.adopted_at = self._clock()
            await s.flush()
            held = {*await s.scalars(select(Channel.channel_uuid))}
        kept = [r for r in old if r.channel_uuid in held]
        return {
            Level.CRITICAL: [r.channel_uuid for r in kept if r.system_alerts != "none"],
            Level.WARNING: [r.channel_uuid for r in kept if r.system_alerts == "all"],
        }

    async def _configs(self) -> bool:
        async with self._sessions() as s:
            old = [*await s.scalars(select(OldConfig).where(OldConfig.adopted_at.is_(None)))]
            versions = await s.scalars(
                select(OldConfigVersion).where(
                    OldConfigVersion.config_uuid.in_([o.config_uuid for o in old])
                )
            )
            written = {(v.config_uuid, v.version): v.definition for v in versions}
        # 逐个：每条规则单独检查写法、单独一个事务，一条转不了不影响别的；只在升级后跑一次
        for row in old:
            live = written.get((row.config_uuid, row.live_version or 0))
            await self._config(row, live)
        return bool(old)

    async def _config(self, row: OldConfig, live: dict[str, Any] | None) -> None:
        async with self._sessions() as s, s.begin():
            mine = await s.scalar(
                select(OldConfig)
                .where(OldConfig.id == row.id, OldConfig.adopted_at.is_(None))
                .with_for_update()
            )
            if mine is None:
                return
            ops = await add_fixed(s)
            fixed = await s.scalar(
                select(OldChannel.channel_uuid).where(OldChannel.fixed.is_(True))
            )
            known = {c: c for c in await s.scalars(select(Channel.channel_uuid))}
            known |= {fixed: ops} if fixed else {}
            rule = await self._new_rule(s, row.config_uuid, row.name, Engine.PROMQL, row.updated_by)
            given = live or row.draft or {}
            try:
                d = from_platform({**given, "name": rule.name}, ops, known)
                await self._checker.check(render([_alone(rule, d)], BUILTIN_WORDS).text)
            except (Unconvertible, MonitoringError, ValueError, KeyError) as exc:
                logger.warning("「%s」没能换成新的写法：%s", row.name, exc)
                rule.problem = t("adoption.failed")
                rule.draft = _bare(rule.name, str(given.get("query") or "")).model_dump(mode="json")
            else:
                await self._settle(s, rule, d, "", row.state if live else "draft")
            mine.adopted_at = self._clock()

    async def _new_rule(
        self, s: AsyncSession, rule_uuid: UUID, name: str, engine: Engine, author: str
    ) -> Rule:
        taken = {*await s.scalars(select(Rule.name))}
        rule = Rule(
            rule_uuid=rule_uuid,
            name=free_name(name, taken),
            engine=engine.value,
            state=RuleState.DRAFT.value,
            views="",
            live_views="",
            revision=1,
            updated_by=author,
            updated_by_uid="",
            edited_at=self._clock(),
        )
        s.add(rule)
        await s.flush()
        return rule

    async def _settle(
        self, s: AsyncSession, rule: Rule, d: RuleDef, views: str, state: str
    ) -> None:
        if state == RuleState.DRAFT.value:
            rule.draft, rule.views = d.model_dump(mode="json"), views
            return
        edition = Edition(d, views, t("change.adopted"))
        await put_live(s, rule, edition, Author(rule.updated_by), self._clock())
        rule.state = state

    async def _waiting(self) -> list[tuple[UUID, UUID]]:
        async with self._sessions() as s:
            rules = await s.scalars(
                select(OldRule.tenant_uuid).where(OldRule.adopted_at.is_(None)).distinct()
            )
            alerts = await s.scalars(select(Alert.tenant_uuid).where(Alert.version == 0).distinct())
            return [(tenant, tenant) for tenant in {*rules, *alerts}]

    async def _rules(self, tenant: UUID) -> None:
        async with self._sessions() as s:
            content = await s.scalar(select(OldCatalogue.content).limit(1)) or {}
            rows = [*await s.scalars(select(OldRule).order_by(OldRule.id))]
            versions = await s.scalars(
                select(OldRuleVersion).where(
                    OldRuleVersion.rule_uuid.in_([r.rule_uuid for r in rows])
                )
            )
            written = {(v.rule_uuid, v.version): v.definition for v in versions}
        old = {r.rule_uuid: _Old(r, written.get((r.rule_uuid, r.live_version or 0))) for r in rows}
        # 逐个：每条规则是各自的一句 SQL，换之前先查一次、和原来的数对一遍；只在升级后跑一次
        for one in old.values():
            if one.row.adopted_at is None:
                await self._rule(tenant, one, content)
        await self._alerts(old, content)

    async def _rule(self, tenant: UUID, one: _Old, catalog: dict[str, Any]) -> None:
        row, given = one.row, one.live or one.row.draft or {}
        d, table, why = None, None, None
        try:
            d = from_metric({**given, "name": row.name}, catalog)
            asker = Asker(tenant, None, platform=False)
            table = await self._queries.sql(d.query, asker, GrantedPermit())
            d = table.fitted(d)
        except (ViewsUnreadable, ViewsBusy):
            raise
        except (Unconvertible, AppError, ValueError, KeyError) as exc:
            logger.warning("「%s」没能换成 SQL：%s", row.name, exc)
            why = t("adoption.failed")
        async with self._sessions() as s, s.begin():
            mine = await s.scalar(
                select(OldRule)
                .where(OldRule.id == row.id, OldRule.adopted_at.is_(None))
                .with_for_update()
            )
            if mine is None:
                return
            rule = await self._new_rule(s, row.rule_uuid, row.name, Engine.SQL, row.updated_by)
            if d is None or table is None:
                query = d.query if d is not None else ""
                rule.draft = _bare(rule.name, query).model_dump(mode="json")
            else:
                d = d.model_copy(update={"name": rule.name})
                views = views_text(v.name for v in table.views)
                state = row.state if one.live else RuleState.DRAFT.value
                if not await self._same(s, rule, d, table, given, catalog):
                    state, why = RuleState.DRAFT.value, t("adoption.differs")
                await self._settle(s, rule, d, views, state)
                if rule.state == RuleState.ON.value:
                    s.add(RuleProgress(rule_uuid=rule.rule_uuid, views=views, failures=0))
            rule.problem = why
            mine.adopted_at = self._clock()

    async def _same(
        self,
        s: AsyncSession,
        rule: Rule,
        d: RuleDef,
        table: Table,
        given: dict[str, Any],
        catalog: dict[str, Any],
    ) -> bool:
        if table.until is None:
            return True
        day = (table.until - timedelta(days=1)).date()
        old = await s.scalars(
            select(Alert).where(
                Alert.rule_uuid == rule.rule_uuid,
                Alert.open_key.is_not(None),
                Alert.version == 0,
                Alert.data_date == day,
            )
        )
        live = LiveRule(rule.rule_uuid, rule.tenant_uuid, rule.name, None, True, 1, "", d)
        now = {r.key: r.row.get(str(given["metric"])) for r in readings(live, table)}
        for alert in old:
            value = now.get(old_object_key(given, catalog, alert.object_key))
            if not isinstance(value, int | float) or alert.value is None:
                return False
            if abs(value - alert.value) > CLOSE * max(1.0, abs(alert.value) * 0.001):
                return False
        return True

    async def _alerts(self, old: Mapping[UUID, _Old], catalog: dict[str, Any]) -> None:
        tables = [x["table"] for x in catalog.get("tables") or []]
        async with self._sessions() as s, s.begin():
            rows = await s.scalars(
                select(Alert)
                .where(Alert.version == 0)
                .order_by(Alert.open_key.is_(None), Alert.id)
                .limit(ALERTS_AT_ONCE)
                .with_for_update(skip_locked=True)
            )
            kept = {
                r.rule_uuid: r
                for r in await s.scalars(select(Rule).where(Rule.rule_uuid.in_([*old])))
            }
            for alert in rows:
                rule, was = kept.get(alert.rule_uuid), old.get(alert.rule_uuid)
                alert.views = (rule.views if rule else "") or views_text(tables[:1]) or "-"
                alert.about = {**old_about(alert.about or {}, alert.value)}
                alert.version = 1
                given = (was.live or was.row.draft) if was else None
                if alert.open_key is None or given is None:
                    continue
                if rule is None or rule.state != RuleState.ON.value:
                    alert.open_key, alert.ended_at = None, self._clock()
                    alert.end_reason, alert.tell_at = "stopped", None
                    continue
                alert.object_key = old_object_key(given, catalog, alert.object_key)
                alert.open_key = f"{alert.rule_uuid}:{alert.object_key}"
                levels = [x["level"] for x in given["levels"]]
                alert.hits = [levels.index(alert.level)] if alert.level in levels else [0]
                alert.told_hits = [*alert.hits] if alert.told_level else []


def _alone(rule: Rule, d: RuleDef) -> LiveRule:
    return LiveRule(rule.rule_uuid, rule.tenant_uuid, rule.name, None, True, 0, "", d)


def _bare(name: str, query: str) -> RuleDef:
    return RuleDef.model_validate({"name": name, "query": query, "conditions": [{}]})


class AdoptJob(Job):
    type = "monitoring.adopt"
    description = t("job.adopt")

    def __init__(self, adoption: Adoption, keep: Callable[[], Any]) -> None:
        self._adoption = adoption
        self._keep = keep

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        try:
            if await self._adoption.run():
                await self._keep()
        except MonitoringError as exc:
            logger.warning("这次没补成内置规则，下次再试：%s", exc.message)
