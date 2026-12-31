from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from atlas_dataviews import PersonPermit, SqlRefused, ViewDenied, ViewError, ViewQueries
from sqlalchemy import case, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Member
from ..alerts.model import Alert, EndReason, end_alerts
from ..db.session import Sessions
from ..errors import Conflict, Invalid, MonitoringError, NotFound
from ..i18n import t
from ..notify.model import Channel
from ..release import ReleaseService
from ..rules import (
    NAME_MAX,
    Engine,
    Problem,
    Rule,
    RuleDef,
    RuleProgress,
    RuleState,
    RuleVersion,
    Table,
    changes,
    problems,
    table_problems,
)
from ..rules.engines import RuleQueries
from ..rules.live import live_rules
from ..rules.model import views_text
from ..rules.versions import Author, Edition, put_live, version_of
from ..settings import MonitoringSettings
from ..sight import Sight
from .builtin import BUILTIN, default_of

__all__ = ["Change", "RuleFilter", "RuleService", "RuleView"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RuleView:
    rule: Rule
    live: RuleDef | None
    draft: RuleDef | None
    firing: int = 0
    default: RuleDef | None = None
    waiting: str | None = None

    @property
    def shown(self) -> RuleDef:
        found = self.live or self.draft
        assert found is not None
        return found

    @property
    def customized(self) -> bool:
        if self.default is None:
            return False
        return self.draft is not None or self.shown.digest != self.default.digest

    @property
    def default_changed(self) -> bool:
        return self.default is not None and self.rule.default_digest != self.default.digest


@dataclass(frozen=True)
class RuleFilter:
    search: str = ""
    engine: Engine | None = None
    state: RuleState | None = None


@dataclass(frozen=True)
class Change:
    definition: RuleDef
    revision: int | None = None
    publish: bool = False
    summary: str | None = None
    engine: Engine = Engine.SQL


class RuleService:
    def __init__(
        self,
        sessions: Sessions,
        *,
        views: ViewQueries,
        permit: PersonPermit,
        queries: RuleQueries,
        releases: ReleaseService,
        evaluate: Callable[[UUID], Awaitable[object]],
        settings: MonitoringSettings,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._views = views
        self._permit = permit
        self._queries = queries
        self._releases = releases
        self._evaluate = evaluate
        self._settings = settings
        self._clock = clock

    async def page(
        self, sight: Sight, wanted: RuleFilter, *, offset: int, limit: int
    ) -> tuple[list[RuleView], int]:
        stmt = select(Rule).where(sight.where(Rule.engine, Rule.views))
        if wanted.search:
            stmt = stmt.where(Rule.name.icontains(wanted.search, autoescape=True))
        if wanted.engine is not None:
            stmt = stmt.where(Rule.engine == wanted.engine.value)
        if wanted.state is not None:
            stmt = stmt.where(Rule.state == wanted.state.value)
        own_first = case((Rule.builtin_code.is_(None), 0), else_=1)
        async with self._sessions() as s:
            total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
            rows = await s.scalars(
                stmt.order_by(own_first, Rule.id.desc()).offset(offset).limit(limit)
            )
            return await self._viewed(s, [*rows]), total or 0

    async def count(self) -> int:
        async with self._sessions() as s:
            return await _own_count(s)

    async def get(self, sight: Sight, rule_uuid: UUID) -> RuleView:
        async with self._sessions() as s:
            return (await self._viewed(s, [await _find(s, sight, rule_uuid)]))[0]

    async def named(self, sight: Sight, name: str) -> RuleView | None:
        async with self._sessions() as s:
            rule = await s.scalar(
                select(Rule).where(Rule.name == name, sight.where(Rule.engine, Rule.views))
            )
            return (await self._viewed(s, [rule]))[0] if rule else None

    async def _viewed(self, s: AsyncSession, rows: Sequence[Rule]) -> list[RuleView]:
        uuids = [r.rule_uuid for r in rows]
        live = await live_rules(s, uuids)
        firing = await s.execute(
            select(Alert.rule_uuid, func.count())
            .where(Alert.rule_uuid.in_(uuids), Alert.open_key.is_not(None))
            .group_by(Alert.rule_uuid)
        )
        counts = {uuid: n for uuid, n in firing}
        progress = await s.scalars(select(RuleProgress).where(RuleProgress.rule_uuid.in_(uuids)))
        waiting = {p.rule_uuid: p.problem for p in progress if p.failures}
        ops = await _ops_channel(s) if any(r.builtin_code for r in rows) else None
        return [
            RuleView(
                r,
                live[r.rule_uuid].definition if r.rule_uuid in live else None,
                r.draft_definition,
                counts.get(r.rule_uuid, 0),
                _default(r, ops),
                waiting.get(r.rule_uuid),
            )
            for r in rows
        ]

    async def save(self, who: Member, sight: Sight, rule_uuid: UUID | None, change: Change) -> UUID:
        who.must_configure()
        if change.engine is Engine.PROMQL:
            who.must_run_platform()
        if not change.definition.name:
            _refuse([Problem("name", t("rule.enterName"))])
        if not change.publish:
            return await self._save_draft(who, sight, rule_uuid, change)
        async with self._sessions() as s:
            rule = await _find(s, sight, rule_uuid) if rule_uuid else None
            if rule is not None:
                _same_revision(rule, change)
            await _name_free(s, change.definition.name, rule_uuid)
            if rule is None:
                await self._room(s)
            before = await live_rules(s, [rule_uuid]) if rule_uuid else {}
            given = await _with_channels(s, change.definition, rule)
            default = _default(rule, await _ops_channel(s)) if rule and rule.builtin_code else None
        edition = await self._checked(who, change.engine, given)
        old = before[rule.rule_uuid].definition if rule and rule.rule_uuid in before else None
        edition = replace(
            edition,
            summary=change.summary or changes(old, edition.definition),
            default_digest=default.digest if default else None,
        )
        if change.engine is Engine.PROMQL:
            return await self._release(who, rule, change, edition)
        return await self._publish(who, sight, rule_uuid, change, edition)

    async def _checked(self, who: Member, engine: Engine, d: RuleDef) -> Edition:
        _refuse([p for p in problems(d, engine, d.channels) if p.field == "query"])
        table = await self._run(who, engine, d.query)
        promql = engine is Engine.PROMQL
        d = table.fitted(d)
        most = self._settings.biz_max_objects
        _refuse([*table_problems(table, most, promql=promql), *problems(d, engine, d.channels)])
        return Edition(d, views_text(v.name for v in table.views), "")

    async def _run(self, who: Member, engine: Engine, query: str) -> Table:
        if engine is Engine.PROMQL:
            return await self._queries.promql(query)
        return await self._queries.sql(query, who.asker, self._permit)

    async def _draft_views(self, who: Member, query: str) -> str:
        if not query.strip():
            return ""
        try:
            checked = await self._views.check(query, who.asker, self._permit)
            return views_text(v.name for v in checked.views)
        except ViewDenied:
            raise
        except SqlRefused:
            known = {v.name.lower(): v for v in await self._views.views(who.asker)}
            words = {w.lower() for w in re.findall(r"\w+", query)}
            used = [v for name, v in known.items() if name in words]
            if missing := await self._permit.missing(used, who.asker):
                raise ViewDenied(missing) from None
            return views_text(v.name for v in used)

    async def _save_draft(
        self, who: Member, sight: Sight, rule_uuid: UUID | None, change: Change
    ) -> UUID:
        sql = change.engine is Engine.SQL
        views = await self._draft_views(who, change.definition.query) if sql else ""
        try:
            async with self._sessions() as s, s.begin():
                await _name_free(s, change.definition.name, rule_uuid)
                rule = await self._open(s, sight, rule_uuid, change)
                self._stamp(rule, who)
                d = await _with_channels(s, change.definition, rule)
                rule.draft = d.model_dump(mode="json")
                rule.views = views_text({*views.split(","), *rule.live_views.split(",")} - {""})
                if rule.live_version is None:
                    rule.name = d.name
        except IntegrityError as exc:
            raise _taken(change.definition.name) from exc
        return rule.rule_uuid

    async def _publish(
        self,
        who: Member,
        sight: Sight,
        rule_uuid: UUID | None,
        change: Change,
        edition: Edition,
    ) -> UUID:
        now = self._clock()
        try:
            async with self._sessions() as s, s.begin():
                rule = await self._open(s, sight, rule_uuid, change)
                self._stamp(rule, who)
                await s.flush()
                await put_live(s, rule, edition, _author(who), now)
                await _follow(s, rule)
        except IntegrityError as exc:
            raise _taken(change.definition.name) from exc
        await self._evaluate_now(rule.rule_uuid)
        return rule.rule_uuid

    async def _release(
        self, who: Member, rule: Rule | None, change: Change, edition: Edition
    ) -> UUID:
        if rule is not None:
            back = change.summary is not None
            await self._releases.publish(rule.rule_uuid, edition, _author(who), rollback=back)
            return rule.rule_uuid
        d = edition.definition
        async with self._sessions() as s, s.begin():
            rule = Rule(name=d.name, engine=Engine.PROMQL.value, draft=d.model_dump(mode="json"))
            self._stamp(rule, who)
            s.add(rule)
        try:
            await self._releases.publish(rule.rule_uuid, edition, _author(who))
        except (MonitoringError, OSError):
            async with self._sessions() as s, s.begin():
                await s.execute(delete(Rule).where(Rule.rule_uuid == rule.rule_uuid))
            raise
        return rule.rule_uuid

    async def _open(
        self, s: AsyncSession, sight: Sight, rule_uuid: UUID | None, change: Change
    ) -> Rule:
        if rule_uuid is not None:
            rule = await _find(s, sight, rule_uuid, lock=True)
            _same_revision(rule, change)
            rule.revision += 1
            return rule
        await self._room(s)
        rule = Rule(
            name=change.definition.name,
            engine=change.engine.value,
            state=RuleState.DRAFT.value,
            views="",
            live_views="",
            revision=1,
        )
        s.add(rule)
        return rule

    async def _room(self, s: AsyncSession) -> None:
        most = self._settings.biz_max_rules
        if await _own_count(s) >= most:
            raise Conflict("RULES_FULL", t("rule.full", count=most))

    def _stamp(self, rule: Rule, who: Member) -> None:
        rule.updated_by, rule.updated_by_uid = who.name, who.uid
        rule.edited_at = self._clock()

    async def switch(self, who: Member, sight: Sight, rule_uuid: UUID, *, on: bool) -> None:
        who.must_configure()
        view = await self.get(sight, rule_uuid)
        if view.live is None:
            raise Conflict("RULE_STATE", t("rule.publishFirst"))
        if view.rule.state == (RuleState.ON if on else RuleState.OFF).value:
            return
        engine = Engine(view.rule.engine)
        if on:
            async with self._sessions() as s:
                own = await _with_channels(s, view.live, view.rule)
            _refuse(problems(own, engine, own.channels))
        if engine is Engine.PROMQL:
            await self._releases.switch(rule_uuid, on=on, who=_author(who))
            return
        async with self._sessions() as s, s.begin():
            rule = await _find(s, sight, rule_uuid, lock=True)
            rule.state = (RuleState.ON if on else RuleState.OFF).value
            rule.revision += 1
            self._stamp(rule, who)
            if on:
                await _follow(s, rule)
            else:
                await self._stop(s, rule_uuid)
        if on:
            await self._evaluate_now(rule_uuid)

    async def _stop(self, s: AsyncSession, rule_uuid: UUID) -> None:
        await end_alerts(s, rule_uuid, EndReason.STOPPED, self._clock())
        await s.execute(delete(RuleProgress).where(RuleProgress.rule_uuid == rule_uuid))

    async def copy(self, who: Member, sight: Sight, rule_uuid: UUID) -> UUID:
        who.must_configure()
        async with self._sessions() as s, s.begin():
            view = (await self._viewed(s, [await _find(s, sight, rule_uuid)]))[0]
            await self._room(s)
            name = await _copy_name(s, view.shown.name)
            twin = Rule(
                name=name,
                engine=view.rule.engine,
                state=RuleState.DRAFT.value,
                views=view.rule.views,
                live_views="",
                draft=view.shown.model_copy(update={"name": name}).model_dump(mode="json"),
                revision=1,
            )
            self._stamp(twin, who)
            s.add(twin)
        return twin.rule_uuid

    async def delete(self, who: Member, sight: Sight, rule_uuid: UUID) -> None:
        who.must_configure()
        view = await self.get(sight, rule_uuid)
        if view.rule.builtin_code:
            raise Conflict("RULE_STATE", t("rule.builtinStays"))
        if view.rule.engine == Engine.PROMQL.value and view.rule.state == RuleState.ON.value:
            await self._releases.switch(rule_uuid, on=False, who=_author(who))
        async with self._sessions() as s, s.begin():
            rule = await _find(s, sight, rule_uuid, lock=True)
            await self._stop(s, rule_uuid)
            await s.execute(delete(RuleVersion).where(RuleVersion.rule_uuid == rule_uuid))
            await s.delete(rule)

    async def versions(
        self, sight: Sight, rule_uuid: UUID, *, offset: int, limit: int
    ) -> tuple[list[RuleVersion], int]:
        stmt = select(RuleVersion).where(RuleVersion.rule_uuid == rule_uuid)
        async with self._sessions() as s:
            await _find(s, sight, rule_uuid)
            total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
            rows = await s.scalars(
                stmt.order_by(RuleVersion.version.desc()).offset(offset).limit(limit)
            )
            return [*rows], total or 0

    async def rollback(
        self, who: Member, sight: Sight, rule_uuid: UUID, version: int, *, revision: int
    ) -> None:
        async with self._sessions() as s:
            rule = await _find(s, sight, rule_uuid)
            found = await version_of(s, rule_uuid, version)
        if found is None:
            raise NotFound("VERSION_NOT_FOUND", t("rule.noVersion", version=version))
        said = t("change.rolledBack", version=version)
        change = Change(found.read(), revision, True, said, Engine(rule.engine))
        await self.save(who, sight, rule_uuid, change)

    async def restore(self, who: Member, sight: Sight, rule_uuid: UUID, *, revision: int) -> None:
        view = await self.get(sight, rule_uuid)
        if view.default is None:
            raise Conflict("RULE_STATE", t("rule.noDefault"))
        change = Change(view.default, revision, True, t("change.restored"), Engine.PROMQL)
        await self.save(who, sight, rule_uuid, change)

    async def _evaluate_now(self, rule_uuid: UUID) -> None:
        try:
            await self._evaluate(rule_uuid)
        except (MonitoringError, ViewError, OSError) as exc:
            logger.warning("发布以后没有马上算成，等下一轮：%s", type(exc).__name__)


async def _own_count(s: AsyncSession) -> int:
    own = select(func.count()).select_from(Rule).where(Rule.builtin_code.is_(None))
    return await s.scalar(own) or 0


async def _ops_channel(s: AsyncSession) -> UUID | None:
    found: UUID | None = await s.scalar(
        select(Channel.channel_uuid).where(Channel.fixed.is_(True)).limit(1)
    )
    return found


def _default(rule: Rule, ops: UUID | None) -> RuleDef | None:
    one = BUILTIN.get(rule.builtin_code or "")
    return default_of(one, ops) if one is not None and ops is not None else None


def _author(who: Member) -> Author:
    return Author(who.name, who.uid)


def _same_revision(rule: Rule, change: Change) -> None:
    if rule.engine != change.engine.value:
        raise Conflict("RULE_STATE", t("rule.engineFixed"))
    if change.revision != rule.revision:
        raise Conflict("RULE_CHANGED", t("rule.changedBy", who=rule.updated_by))


async def _follow(s: AsyncSession, rule: Rule) -> None:
    await s.execute(delete(RuleProgress).where(RuleProgress.rule_uuid == rule.rule_uuid))
    s.add(RuleProgress(rule_uuid=rule.rule_uuid, views=rule.live_views, failures=0))


async def _find(s: AsyncSession, sight: Sight, rule_uuid: UUID, *, lock: bool = False) -> Rule:
    stmt = select(Rule).where(Rule.rule_uuid == rule_uuid)
    rule = await s.scalar(stmt.with_for_update() if lock else stmt)
    if rule is None or not sight.sees(rule):
        raise NotFound("RULE_NOT_FOUND", t("rule.missing"))
    return rule


def _taken(name: str) -> Conflict:
    return Conflict("NAME_TAKEN", t("rule.nameTaken", name=name))


async def _name_free(s: AsyncSession, name: str, rule_uuid: UUID | None) -> None:
    stmt = select(Rule.rule_uuid).where(Rule.name == name)
    if rule_uuid is not None:
        stmt = stmt.where(Rule.rule_uuid != rule_uuid)
    if await s.scalar(stmt) is not None:
        raise _taken(name)


async def _copy_name(s: AsyncSession, name: str) -> str:
    taken = {*await s.scalars(select(Rule.name))}
    n = 1
    while True:
        tail = str(t("rule.copyOf") if n == 1 else t("rule.copyNumber", number=n))
        found = f"{name[: NAME_MAX - len(tail)]}{tail}"
        if found not in taken:
            return found
        n += 1


async def _with_channels(s: AsyncSession, d: RuleDef, rule: Rule | None) -> RuleDef:
    rows = await s.execute(select(Channel.channel_uuid, Channel.fixed))
    own = {uuid: fixed for uuid, fixed in rows}
    always = [uuid for uuid, fixed in own.items() if fixed and rule and rule.builtin_code]
    return d.model_copy(
        update={
            "conditions": [
                c.model_copy(update={"channels": _kept([*always, *c.channels], own)})
                for c in d.conditions
            ]
        }
    )


def _kept(given: Iterable[UUID], own: Collection[UUID]) -> list[UUID]:
    return [c for c in dict.fromkeys(given) if c in own]


def _refuse(found: Sequence[Problem]) -> None:
    if found:
        shown = [{"field": p.field, "message": p.message} for p in found]
        raise Invalid("RULE_INVALID", found[0].message, problems=shown)
