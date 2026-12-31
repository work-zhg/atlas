from __future__ import annotations

import logging
from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from atlas_base import utcnow
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..alerts.model import EndReason, end_alerts
from ..db.session import Sessions
from ..errors import Conflict, MonitoringError, NotFound
from ..i18n import t
from ..metrics import PrometheusClient
from ..rules import Engine, Rule, RuleDef, RuleState
from ..rules.live import LiveRule, live_rules
from ..rules.versions import Author, Edition, put_live, version_of
from ..settings import MonitoringSettings
from .model import IN_PROGRESS, Release, ReleaseAction, ReleaseStatus
from .rulefile import REVISION_RULE, BuiltinWords, RuleFile, render
from .store import RuleChecker, RuleStore

__all__ = ["ReleaseService"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Wanted:
    edition: Edition | None
    fresh: bool


class ReleaseService:
    def __init__(
        self,
        sessions: Sessions,
        *,
        prometheus: PrometheusClient,
        checker: RuleChecker,
        store: RuleStore,
        settings: MonitoringSettings,
        builtin: BuiltinWords,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._sessions = sessions
        self._prometheus = prometheus
        self._checker = checker
        self._store = store
        self._settings = settings
        self._builtin = builtin
        self._clock = clock

    async def publish(
        self, rule_uuid: UUID, edition: Edition, who: Author, *, rollback: bool = False
    ) -> Release:
        action = ReleaseAction.ROLLBACK if rollback else ReleaseAction.PUBLISH
        return await self._apply(rule_uuid, action, who, _Wanted(edition, fresh=True))

    async def switch(self, rule_uuid: UUID, *, on: bool, who: Author) -> Release:
        async with self._sessions() as s:
            live = (await live_rules(s, [rule_uuid])).get(rule_uuid)
        if live is None:
            raise Conflict("RULE_STATE", t("rule.publishFirst"))
        if not on:
            return await self._apply(rule_uuid, ReleaseAction.DISABLE, who, _Wanted(None, False))
        edition = Edition(live.definition, live.views, "")
        return await self._apply(rule_uuid, ReleaseAction.ENABLE, who, _Wanted(edition, False))

    async def _apply(
        self, rule_uuid: UUID, action: ReleaseAction, who: Author, wanted: _Wanted
    ) -> Release:
        rule = await self._rule(rule_uuid)
        release = await self._hold(rule, action, who)
        try:
            d = wanted.edition.definition if wanted.edition else None
            file = await self._file_with(rule, d)
            await self._checker.check(file.text)
            async with self._sessions() as s, s.begin():
                await self._switch(s, rule_uuid, wanted, who)
                await s.execute(
                    update(Release)
                    .where(Release.release_uuid == release.release_uuid)
                    .values(revision=file.revision)
                )
        except IntegrityError as exc:
            await self._drop(release.release_uuid)
            raise Conflict("NAME_TAKEN", t("release.nameTaken")) from exc
        except BaseException:
            await self._drop(release.release_uuid)
            raise
        try:
            await self._store.write(file.text)
        except MonitoringError as exc:
            await self._restore(release.release_uuid, exc.message)
            raise
        return await self._get(release.release_uuid)

    async def _rule(self, rule_uuid: UUID) -> Rule:
        async with self._sessions() as s:
            rule = await s.scalar(select(Rule).where(Rule.rule_uuid == rule_uuid))
        if rule is None:
            raise NotFound("RULE_NOT_FOUND", t("rule.missing"))
        return rule

    async def _hold(self, rule: Rule, action: ReleaseAction, who: Author) -> Release:
        release = Release(
            config_uuid=rule.rule_uuid,
            action=action.value,
            status=ReleaseStatus.APPLYING.value,
            before={
                "state": rule.state,
                "live_version": rule.live_version,
                "name": rule.name,
            },
            author=who.name,
            lock=IN_PROGRESS,
            created_at=self._clock(),
        )
        try:
            async with self._sessions() as s, s.begin():
                s.add(release)
        except IntegrityError as exc:
            raise Conflict("RELEASE_BUSY", t("release.busy")) from exc
        return release

    async def _drop(self, release_uuid: UUID) -> None:
        async with self._sessions() as s, s.begin():
            await s.execute(delete(Release).where(Release.release_uuid == release_uuid))

    async def _live(self) -> dict[UUID, LiveRule]:
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as s:
                return await live_rules(s, engine=Engine.PROMQL)

    async def _file_with(self, rule: Rule, d: RuleDef | None) -> RuleFile:
        everything = await self._live()
        everything.pop(rule.rule_uuid, None)
        if d is not None:
            code, tenant = rule.builtin_code, rule.tenant_uuid
            everything[rule.rule_uuid] = LiveRule(
                rule.rule_uuid, tenant, d.name, code, True, 0, "", d
            )
        return render(everything.values(), self._builtin)

    async def _switch(self, s: AsyncSession, rule_uuid: UUID, wanted: _Wanted, who: Author) -> None:
        rule = await s.scalar(select(Rule).where(Rule.rule_uuid == rule_uuid).with_for_update())
        if rule is None:
            raise NotFound("RULE_NOT_FOUND", t("rule.missing"))
        now = self._clock()
        rule.updated_by, rule.updated_by_uid, rule.edited_at = who.name, who.uid, now
        rule.revision += 1
        if wanted.edition is None:
            rule.state = RuleState.OFF.value
            await end_alerts(s, rule_uuid, EndReason.STOPPED, now)
        elif wanted.fresh:
            await put_live(s, rule, wanted.edition, who, now)
        else:
            rule.state = RuleState.ON.value

    async def watch(self) -> None:
        with TenantScope.system(SystemReason.SWEEP):
            await self._watch()

    async def _watch(self) -> None:
        async with self._sessions() as s:
            release = await s.scalar(select(Release).where(Release.lock == IN_PROGRESS))
        if release is None:
            return
        age = self._clock() - release.created_at
        overdue = age > timedelta(seconds=self._settings.release_timeout_s)
        if not release.revision:
            if overdue:
                await self._drop(release.release_uuid)
            return
        try:
            loaded = await self.loaded_revision()
        except MonitoringError as exc:
            loaded, why = None, exc.message
        else:
            why = t("release.notLoaded")
        if loaded == release.revision:
            await self._finish(release.release_uuid)
        elif overdue:
            await self._revert(release, why)

    async def loaded_revision(self) -> str | None:
        for group in await self._prometheus.rule_groups():
            for rule in group.rules:
                if rule.get("name") == REVISION_RULE:
                    return str(rule.get("labels", {}).get("revision", ""))
        return None

    async def _revert(self, release: Release, why: str) -> None:
        before, rule = release.before, await self._rule(release.config_uuid)
        old = None
        if before["state"] == RuleState.ON.value:
            async with self._sessions() as s:
                version = await version_of(s, rule.rule_uuid, before["live_version"])
            old = version.read() if version else None
        file = await self._file_with(rule, old)
        await self._store.write(file.text)
        await self._restore(release.release_uuid, why)
        logger.error("告警规则没有生效，已放回上一版：%s", why)

    async def _restore(self, release_uuid: UUID, why: str) -> None:
        async with self._sessions() as s, s.begin():
            release = await s.scalar(
                select(Release).where(Release.release_uuid == release_uuid).with_for_update()
            )
            if release is None or release.lock is None:
                return
            rule = await s.scalar(
                select(Rule).where(Rule.rule_uuid == release.config_uuid).with_for_update()
            )
            if rule is not None:
                await self._put_back(s, rule, release)
            release.status, release.why = ReleaseStatus.REVERTED.value, why
            release.lock, release.finished_at = None, self._clock()

    async def _put_back(self, s: AsyncSession, rule: Rule, release: Release) -> None:
        before, attempted = release.before, rule.live_version
        rule.state, rule.live_version = before["state"], before["live_version"]
        if attempted != rule.live_version and attempted is not None:
            failed = await version_of(s, rule.rule_uuid, attempted)
            if failed is not None:
                if release.action == ReleaseAction.PUBLISH.value and rule.draft is None:
                    rule.draft = failed.definition
                await s.delete(failed)
        if rule.draft is None and not await _name_taken(s, before["name"], rule):
            rule.name = before["name"]

    async def _finish(self, release_uuid: UUID) -> None:
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(Release)
                .where(Release.release_uuid == release_uuid)
                .values(status=ReleaseStatus.LIVE.value, lock=None, finished_at=self._clock())
            )

    async def _get(self, release_uuid: UUID) -> Release:
        async with self._sessions() as s:
            row = await s.scalar(select(Release).where(Release.release_uuid == release_uuid))
        if row is None:
            raise NotFound("RULE_NOT_FOUND", t("release.missing"))
        return row

    async def latest(self, rule_uuids: Collection[UUID]) -> dict[UUID, Release]:
        newest = (
            select(Release.id)
            .where(Release.config_uuid.in_(rule_uuids))
            .distinct(Release.config_uuid)
            .order_by(Release.config_uuid, Release.id.desc())
        )
        async with self._sessions() as s:
            rows = await s.scalars(select(Release).where(Release.id.in_(newest)))
            return {r.config_uuid: r for r in rows}

    async def text(self) -> str:
        return render((await self._live()).values(), self._builtin).text

    async def keep(self) -> None:
        async with self._sessions() as s:
            if await s.scalar(select(Release.id).where(Release.lock == IN_PROGRESS)):
                return
        file = render((await self._live()).values(), self._builtin)
        if await self.loaded_revision() != file.revision:
            logger.warning("Prometheus 上的规则不是现在这一版，重写一遍")
            await self._checker.check(file.text)
            await self._store.write(file.text)


async def _name_taken(s: AsyncSession, name: str, rule: Rule) -> bool:
    other = select(Rule.id).where(
        Rule.tenant_uuid == rule.tenant_uuid, Rule.name == name, Rule.id != rule.id
    )
    return await s.scalar(other.limit(1)) is not None
