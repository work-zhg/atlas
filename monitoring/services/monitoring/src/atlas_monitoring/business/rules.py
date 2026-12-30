from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..configs import Problem
from ..db.session import Sessions
from ..errors import Conflict, Invalid, MonitoringError, NotFound, Unavailable
from ..i18n import t
from ..settings import MonitoringSettings
from .access import Member
from .catalog import Catalog, CatalogBook, Found
from .definition import RuleDef, changed, problems
from .evaluate import Evaluator, live_rules
from .model import BizAlert, BizChannel, EndReason, Rule, RuleState, RuleVersion
from .numbers import Numbers
from .readings import Readings
from .sources import SourceService

__all__ = ["RuleService", "RuleView", "too_many_objects"]

logger = logging.getLogger(__name__)

NAME_MAX = 60


@dataclass(frozen=True)
class RuleView:
    rule: Rule
    live: RuleDef | None
    draft: RuleDef | None
    firing: int = 0

    @property
    def shown(self) -> RuleDef:
        found = self.live or self.draft
        assert found is not None
        return found


@dataclass(frozen=True)
class _Change:
    who: Member
    definition: RuleDef
    revision: int | None
    publish: bool
    changes: str | None = None


def too_many_objects(d: RuleDef, count: int, most: int) -> Problem | None:
    if not d.group or count <= most:
        return None
    return Problem("group", t("business.tooManyObjects", count=count, most=most))


class RuleService:
    def __init__(
        self,
        sessions: Sessions,
        *,
        sources: SourceService,
        catalogs: CatalogBook,
        readings: Readings,
        evaluator: Evaluator,
        settings: MonitoringSettings,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._sources = sources
        self._catalogs = catalogs
        self._readings = readings
        self._evaluator = evaluator
        self._settings = settings
        self._clock = clock

    async def page(
        self,
        who: Member,
        *,
        search: str,
        category: str,
        state: RuleState | None,
        offset: int,
        limit: int,
    ) -> tuple[list[RuleView], int]:
        stmt = select(Rule).where(_seen_by(who))
        if search:
            stmt = stmt.where(Rule.name.icontains(search, autoescape=True))
        if category:
            stmt = stmt.where(Rule.category == category)
        if state is not None:
            stmt = stmt.where(Rule.state == state.value)
        async with self._sessions() as s:
            total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
            rows = await s.scalars(stmt.order_by(Rule.id.desc()).offset(offset).limit(limit))
            return await self._views(s, [*rows]), total or 0

    async def count(self) -> int:
        async with self._sessions() as s:
            return await s.scalar(select(func.count()).select_from(Rule)) or 0

    async def get(self, who: Member, rule_uuid: UUID) -> RuleView:
        async with self._sessions() as s:
            return (await self._views(s, [await _find(s, who, rule_uuid)]))[0]

    async def named(self, who: Member, name: str) -> RuleView | None:
        async with self._sessions() as s:
            rule = await s.scalar(select(Rule).where(Rule.name == name, _seen_by(who)))
            return (await self._views(s, [rule]))[0] if rule else None

    async def _views(self, s: AsyncSession, rows: Sequence[Rule]) -> list[RuleView]:
        uuids = [r.rule_uuid for r in rows]
        live = {x.rule_uuid: x.definition for x in await live_rules(s, uuids)}
        firing = await s.execute(
            select(BizAlert.rule_uuid, func.count())
            .where(BizAlert.rule_uuid.in_(uuids), BizAlert.open_key.is_not(None))
            .group_by(BizAlert.rule_uuid)
        )
        counts = Counter({uuid: n for uuid, n in firing})
        return [
            RuleView(
                r,
                live.get(r.rule_uuid),
                RuleDef.model_validate(r.draft) if r.draft else None,
                counts[r.rule_uuid],
            )
            for r in rows
        ]

    async def create(self, who: Member, given: RuleDef, *, publish: bool) -> UUID:
        return await self._store(None, _Change(who, given, None, publish))

    async def save(
        self, who: Member, rule_uuid: UUID, given: RuleDef, *, revision: int, publish: bool
    ) -> UUID:
        return await self._store(rule_uuid, _Change(who, given, revision, publish))

    async def _store(self, rule_uuid: UUID | None, change: _Change) -> UUID:
        catalog = await self._catalog()
        found = catalog.find(change.definition.metric)
        if found is None:
            _refuse([Problem("metric", t("business.metricGone"))])
        assert found is not None
        change.who.must_manage(found.metric.category)
        if not change.definition.name:
            _refuse([Problem("name", t("rule.enterName"))])
        if change.publish:
            await self._few_enough(catalog, found, change.definition)
        now = self._clock()
        async with self._sessions() as s, s.begin():
            await SourceService.lock(s)
            d = await _with_own_channels(s, change.definition)
            if change.publish:
                _refuse(problems(d, catalog, d.channels))
            rule = await self._open(s, rule_uuid, change, d)
            rule.updated_by, rule.updated_by_uid = change.who.name, change.who.uid
            rule.edited_at = now
            if change.publish:
                await self._publish(s, rule, catalog, found, change, d)
            else:
                rule.draft, rule.draft_category = d.model_dump(mode="json"), found.metric.category
                if rule.live_version is None:
                    rule.name, rule.category = d.name, found.metric.category
        if change.publish:
            await self._evaluate_now()
        return rule.rule_uuid

    async def _open(
        self, s: AsyncSession, rule_uuid: UUID | None, change: _Change, d: RuleDef
    ) -> Rule:
        await _name_free(s, d.name, rule_uuid)
        if rule_uuid is not None:
            rule = await _find(s, change.who, rule_uuid, lock=True)
            change.who.must_manage(*rule.categories)
            if change.revision != rule.revision:
                raise Conflict("RULE_CHANGED", t("business.ruleChanged", who=rule.updated_by))
            rule.revision += 1
            return rule
        await self._room(s)
        rule = Rule(name=d.name, state=RuleState.DRAFT.value, revision=1, objects=0)
        s.add(rule)
        return rule

    async def _room(self, s: AsyncSession) -> None:
        most = self._settings.biz_max_rules
        if (await s.scalar(select(func.count()).select_from(Rule)) or 0) >= most:
            raise Conflict("RULES_FULL", t("business.rulesFull", count=most))

    async def _publish(
        self,
        s: AsyncSession,
        rule: Rule,
        catalog: Catalog,
        found: Found,
        change: _Change,
        d: RuleDef,
    ) -> None:
        old = None
        if rule.live_version is not None:
            await s.flush()
            old = (await live_rules(s, [rule.rule_uuid]))[0].definition
            if old.subject != d.subject:
                await self._close(s, rule.rule_uuid, EndReason.CHANGED)
        rule.live_version = (rule.live_version or 0) + 1
        rule.name, rule.category = d.name, found.metric.category
        rule.state, rule.draft, rule.draft_category = RuleState.ON.value, None, None
        rule.problem = None
        await s.flush()
        s.add(
            RuleVersion(
                rule_uuid=rule.rule_uuid,
                version=rule.live_version,
                definition=d.model_dump(mode="json"),
                changes=change.changes or changed(old, d, catalog),
                author=change.who.name,
                author_uid=change.who.uid,
            )
        )
        await SourceService.rules_changed(s)

    async def _few_enough(self, catalog: Catalog, found: Found, d: RuleDef) -> None:
        if not d.group:
            return
        try:
            async with self._readings.open(await self._sources.require()) as db:
                numbers = Numbers(db, catalog)
                day = await numbers.day(found.table)
                count = (await numbers.now(d, found, day)).count if day else 0
        except Unavailable:
            logger.warning("取不到数，发布时没有数对象有几个")
            return
        if hit := too_many_objects(d, count, self._settings.biz_max_objects):
            _refuse([hit])

    async def _close(self, s: AsyncSession, rule_uuid: UUID, why: EndReason) -> None:
        await s.execute(
            update(BizAlert)
            .where(BizAlert.rule_uuid == rule_uuid, BizAlert.open_key.is_not(None))
            .values(open_key=None, ended_at=self._clock(), end_reason=why.value, tell_at=None)
        )

    async def switch(self, who: Member, rule_uuid: UUID, *, on: bool) -> None:
        catalog = await self._catalog()
        async with self._sessions() as s, s.begin():
            await SourceService.lock(s)
            rule = await _find(s, who, rule_uuid, lock=True)
            who.must_manage(*rule.categories)
            wanted = RuleState.ON if on else RuleState.OFF
            if rule.live_version is None:
                raise Conflict("RULE_STATE", t("business.publishFirst"))
            if rule.state == wanted.value:
                return
            if on:
                live = (await live_rules(s, [rule_uuid]))[0].definition
                own = await _with_own_channels(s, live)
                _refuse(problems(own, catalog, own.channels))
                await SourceService.rules_changed(s)
            else:
                await self._close(s, rule_uuid, EndReason.STOPPED)
            rule.state, rule.revision = wanted.value, rule.revision + 1
            rule.updated_by, rule.updated_by_uid = who.name, who.uid
            rule.edited_at = self._clock()
        if on:
            await self._evaluate_now()

    async def copy(self, who: Member, rule_uuid: UUID) -> UUID:
        async with self._sessions() as s, s.begin():
            await SourceService.lock(s)
            rule = await _find(s, who, rule_uuid)
            who.must_manage(*rule.categories)
            await self._room(s)
            given = (await self._views(s, [rule]))[0].shown
            name = await _copy_name(s, given.name)
            twin = Rule(
                name=name,
                state=RuleState.DRAFT.value,
                category=rule.category if rule.live_version else rule.draft_category,
                draft_category=rule.category if rule.live_version else rule.draft_category,
                draft=given.model_copy(update={"name": name}).model_dump(mode="json"),
                revision=1,
                objects=0,
                updated_by=who.name,
                updated_by_uid=who.uid,
                edited_at=self._clock(),
            )
            s.add(twin)
        return twin.rule_uuid

    async def delete(self, who: Member, rule_uuid: UUID) -> None:
        async with self._sessions() as s, s.begin():
            await SourceService.lock(s)
            rule = await _find(s, who, rule_uuid, lock=True)
            who.must_manage(*rule.categories)
            await self._close(s, rule_uuid, EndReason.STOPPED)
            await s.execute(delete(RuleVersion).where(RuleVersion.rule_uuid == rule_uuid))
            await s.delete(rule)

    async def versions(
        self, who: Member, rule_uuid: UUID, *, offset: int, limit: int
    ) -> tuple[list[RuleVersion], int]:
        stmt = select(RuleVersion).where(RuleVersion.rule_uuid == rule_uuid)
        async with self._sessions() as s:
            await _find(s, who, rule_uuid)
            total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
            rows = await s.scalars(
                stmt.order_by(RuleVersion.version.desc()).offset(offset).limit(limit)
            )
            return [*rows], total or 0

    async def rollback(self, who: Member, rule_uuid: UUID, version: int, *, revision: int) -> None:
        async with self._sessions() as s:
            await _find(s, who, rule_uuid)
            found = await s.scalar(
                select(RuleVersion).where(
                    RuleVersion.rule_uuid == rule_uuid, RuleVersion.version == version
                )
            )
        if found is None:
            raise NotFound("VERSION_NOT_FOUND", t("rule.noVersion", version=version))
        given = RuleDef.model_validate(found.definition)
        said = t("change.rolledBack", version=version)
        await self._store(rule_uuid, _Change(who, given, revision, True, said))

    async def _catalog(self) -> Catalog:
        return await self._catalogs.of((await self._sources.require()).provider)

    async def _evaluate_now(self) -> None:
        try:
            await self._evaluator.evaluate()
        except (MonitoringError, OSError) as exc:
            logger.warning("发布以后没有马上算成，等下一轮：%s", type(exc).__name__)


def _seen_by(who: Member) -> ColumnElement[bool]:
    return Rule.category.in_(who.sees) & or_(
        Rule.draft_category.is_(None), Rule.draft_category.in_(who.sees)
    )


async def _find(s: AsyncSession, who: Member, rule_uuid: UUID, *, lock: bool = False) -> Rule:
    stmt = select(Rule).where(Rule.rule_uuid == rule_uuid)
    rule = await s.scalar(stmt.with_for_update() if lock else stmt)
    if rule is None or not rule.categories <= who.sees:
        raise NotFound("RULE_NOT_FOUND", t("business.ruleMissing"))
    return rule


async def _name_free(s: AsyncSession, name: str, rule_uuid: UUID | None) -> None:
    stmt = select(Rule.rule_uuid).where(Rule.name == name)
    if rule_uuid is not None:
        stmt = stmt.where(Rule.rule_uuid != rule_uuid)
    if await s.scalar(stmt) is not None:
        raise Conflict("NAME_TAKEN", t("rule.nameTaken", name=name))


async def _copy_name(s: AsyncSession, name: str) -> str:
    taken = {*await s.scalars(select(Rule.name))}
    n = 1
    while True:
        tail = str(t("business.copyOf", name="") if n == 1 else t("business.copyNumber", number=n))
        found = f"{name[: NAME_MAX - len(tail)]}{tail}"
        if found not in taken:
            return found
        n += 1


async def _with_own_channels(s: AsyncSession, d: RuleDef) -> RuleDef:
    own = {*await s.scalars(select(BizChannel.channel_uuid))}
    levels = [
        x.model_copy(update={"channels": [c for c in dict.fromkeys(x.channels) if c in own]})
        for x in d.levels
    ]
    return d.model_copy(update={"levels": levels})


def _refuse(found: Sequence[Problem]) -> None:
    if found:
        shown = [{"field": p.field, "message": p.message} for p in found]
        raise Invalid("RULE_INVALID", found[0].message, problems=shown)
