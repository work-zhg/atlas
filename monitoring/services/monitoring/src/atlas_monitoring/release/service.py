"""ReleaseService：发布、回滚、停用、启用。四件事都是同一套动作：

    占位（同时只许一次）→ 生成整份文件 → promtool 检查 → 改库 → 写文件 → 等 Prometheus 换上
                                                                  └ 3 分钟没换上：放回上一版

★ 检查没通过的，什么都没改。
★ 改库在写文件之前：写完文件服务就停了，重启以后 watch() 接着等，不会忘。
★ 放回去时，这次的修改留成草稿，写明原因。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection
from datetime import datetime, timedelta
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import ColumnElement, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..configs import Config, ConfigService, ConfigState, ConfigVersion, Definition
from ..configs.definition import changes, problems
from ..configs.service import spec_of
from ..db.session import Sessions
from ..errors import Conflict, Invalid, MonitoringError, NotFound
from ..metrics import MetricStore, QueryRunner, Source
from ..settings import MonitoringSettings
from .model import IN_PROGRESS, Release, ReleaseAction, ReleaseStatus
from .rulefile import REVISION_RULE, RuleFile, render
from .store import RuleChecker, RuleStore

__all__ = ["ReleaseService"]

logger = logging.getLogger(__name__)


class ReleaseService:
    def __init__(
        self,
        sessions: Sessions,
        *,
        configs: ConfigService,
        metrics: MetricStore,
        runner: QueryRunner,
        checker: RuleChecker,
        store: RuleStore,
        settings: MonitoringSettings,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._sessions = sessions
        self._configs = configs
        self._metrics = metrics
        self._runner = runner
        self._checker = checker
        self._store = store
        self._settings = settings
        self._clock = clock

    # ───────────────────────────── 四件事

    async def publish(self, config_uuid: UUID, channels: Collection[UUID], who: str) -> Release:
        config = await self._configs.get(config_uuid)
        draft = config.draft_definition
        if draft is None:
            raise Conflict("CONFIG_STATE", "没有要发布的修改")
        await self._ready(config_uuid, draft, channels)
        live = (await self._configs.live([config_uuid])).get(config_uuid)
        return await self._apply(
            config, ReleaseAction.PUBLISH, who, draft, summary=changes(live, draft)
        )

    async def rollback(
        self, config_uuid: UUID, version: int, channels: Collection[UUID], who: str
    ) -> Release:
        """拿以前的一版再发布一次：版本号接着往上加，记录里看得出回滚过。"""
        config = await self._configs.get(config_uuid)
        if config.live_version == version and config.state == ConfigState.ON.value:
            raise Conflict("CONFIG_STATE", f"现在用的就是第 {version} 版")
        old = (await self._configs.version(config_uuid, version)).read()
        await self._ready(config_uuid, old, channels)
        summary = f"回滚到第 {version} 版"
        return await self._apply(config, ReleaseAction.ROLLBACK, who, old, summary=summary)

    async def enable(self, config_uuid: UUID, channels: Collection[UUID], who: str) -> Release:
        config = await self._configs.get(config_uuid)
        live = (await self._configs.live([config_uuid])).get(config_uuid)
        if config.state != ConfigState.OFF.value or live is None:
            raise Conflict("CONFIG_STATE", "停用着的才能启用")
        await self._ready(config_uuid, live, channels)
        return await self._apply(config, ReleaseAction.ENABLE, who, live)

    async def disable(self, config_uuid: UUID, who: str) -> Release:
        config = await self._configs.get(config_uuid)
        if config.state != ConfigState.ON.value:
            raise Conflict("CONFIG_STATE", "启用着的才能停用")
        return await self._apply(config, ReleaseAction.DISABLE, who, None)

    async def _ready(
        self, config_uuid: UUID, definition: Definition, channels: Collection[UUID]
    ) -> None:
        """能不能发布：都填对了；真的跑一次，列对得上、没超过总上限。"""
        if found := problems(definition, channels):
            raise Invalid(
                "CONFIG_INVALID",
                found[0].message,
                problems=[{"field": p.field, "message": p.message} for p in found],
            )
        value = definition.values[0].column
        result = await self._runner.run(definition.source, definition.query, value_column=value)
        if definition.source is Source.PROMQL and not result.rows:
            # 没有数时看不出带哪些标签；「某个指标没了」这种本来就可能查不到
            return
        rows = spec_of(definition).shape(result)
        if definition.source is Source.SQL:
            total = len(rows) * len(definition.values)
            total += await self._metrics.series_of_others(config_uuid)
            if total > self._settings.max_series:
                raise Invalid(
                    "TOO_MANY_SERIES",
                    f"加上这条一共 {total:,} 条时间序列，超过总上限 {self._settings.max_series:,}",
                )

    # ───────────────────────────── 同一套动作

    async def _apply(
        self,
        config: Config,
        action: ReleaseAction,
        who: str,
        definition: Definition | None,
        *,
        summary: str | None = None,
    ) -> Release:
        """definition：生效以后用哪一份；None = 停用。summary：给了就存成新的一版。"""
        release = await self._hold(config, action, who)
        try:
            file = await self._file_with(config.config_uuid, definition)
            await self._checker.check(file.text)
            async with self._sessions() as s, s.begin():
                await self._switch(s, config.config_uuid, definition, who, summary)
                await s.execute(
                    update(Release)
                    .where(Release.release_uuid == release.release_uuid)
                    .values(revision=file.revision)
                )
        except IntegrityError as exc:
            await self._drop(release.release_uuid)
            raise Conflict("NAME_TAKEN", "那一版的名称现在被别的告警配置用着") from exc
        except BaseException:
            # 库里什么都没改：把占位撤掉，当没有发生过
            await self._drop(release.release_uuid)
            raise
        try:
            await self._store.write(file.text)
        except MonitoringError as exc:
            # 文件没写进去，Prometheus 上还是原来那份：只恢复库
            await self._restore(release.release_uuid, exc.message)
            raise
        return await self._get(release.release_uuid)

    async def _hold(self, config: Config, action: ReleaseAction, who: str) -> Release:
        release = Release(
            config_uuid=config.config_uuid,
            action=action.value,
            status=ReleaseStatus.APPLYING.value,
            before={
                "state": config.state,
                "live_version": config.live_version,
                "name": config.name,
            },
            author=who,
            lock=IN_PROGRESS,
        )
        try:
            async with self._sessions() as s, s.begin():
                s.add(release)
        except IntegrityError as exc:
            raise Conflict(
                "RELEASE_BUSY", "上一次发布还在等 Prometheus 换上新规则，一两分钟后再试"
            ) from exc
        return release

    async def _drop(self, release_uuid: UUID) -> None:
        async with self._sessions() as s, s.begin():
            await s.execute(delete(Release).where(Release.release_uuid == release_uuid))

    async def _file_with(self, config_uuid: UUID, definition: Definition | None) -> RuleFile:
        everything = await self._configs.live()
        everything.pop(config_uuid, None)
        if definition is not None:
            everything[config_uuid] = definition
        return render(everything)

    async def _switch(
        self,
        s: AsyncSession,
        config_uuid: UUID,
        definition: Definition | None,
        who: str,
        summary: str | None,
    ) -> None:
        row = await s.scalar(
            select(Config).where(Config.config_uuid == config_uuid).with_for_update()
        )
        if row is None:
            raise NotFound("CONFIG_NOT_FOUND", "告警配置不存在")
        row.updated_by = who
        if definition is None:
            row.state = ConfigState.OFF.value
            await self._metrics.disable(s, config_uuid)
            return
        if summary is not None:
            row.live_version = await self._next_version(s, config_uuid)
            s.add(
                ConfigVersion(
                    config_uuid=config_uuid,
                    version=row.live_version,
                    definition=definition.model_dump(mode="json"),
                    summary=summary,
                    author=who,
                )
            )
            # 发布途中又存了草稿、回滚时手上还有草稿：都留着
            if row.draft == definition.model_dump(mode="json"):
                row.draft = None
            if row.draft is None:
                row.name = definition.name
        row.state = ConfigState.ON.value
        await self._collect(s, config_uuid, definition, row.live_version or 0)

    @staticmethod
    async def _next_version(s: AsyncSession, config_uuid: UUID) -> int:
        last = await s.scalar(
            select(ConfigVersion.version)
            .where(ConfigVersion.config_uuid == config_uuid)
            .order_by(ConfigVersion.version.desc())
            .limit(1)
        )
        return (last or 0) + 1

    async def _collect(
        self, s: AsyncSession, config_uuid: UUID, definition: Definition, version: int
    ) -> None:
        if definition.source is Source.SQL:
            await self._metrics.enable(
                s, config_uuid, name=definition.name, version=version, spec=spec_of(definition)
            )
        else:
            await self._metrics.disable(s, config_uuid)

    # ───────────────────────────── 等它生效

    async def watch(self) -> None:
        """有正在进行的就看一眼：换上了记成功，太久没换上就放回去。"""
        async with self._sessions() as s:
            release = await s.scalar(select(Release).where(Release.lock == IN_PROGRESS))
        if release is None:
            return
        age = self._clock() - release.created_at
        overdue = age > timedelta(seconds=self._settings.release_timeout_s)
        if not release.revision:
            # 占了位、还没改库就停了
            if overdue:
                await self._drop(release.release_uuid)
            return
        try:
            loaded = await self.loaded_revision()
        except MonitoringError as exc:
            loaded, why = None, exc.message
        else:
            why = "Prometheus 一直没有换上新规则"
        if loaded == release.revision:
            await self._finish(release.release_uuid, ReleaseStatus.LIVE, None)
        elif overdue:
            await self._revert(release, why)

    async def loaded_revision(self) -> str | None:
        """Prometheus 现在算的是哪一版业务规则；一份都没加载是 None。"""
        for group in await self._runner.prometheus.rule_groups():
            for rule in group.rules:
                if rule.get("name") == REVISION_RULE:
                    return str(rule.get("labels", {}).get("revision", ""))
        return None

    async def _revert(self, release: Release, why: str) -> None:
        before = release.before
        old = None
        if before["state"] == ConfigState.ON.value:
            version = await self._configs.version(release.config_uuid, before["live_version"])
            old = version.read()
        file = await self._file_with(release.config_uuid, old)
        # 先写文件再改库：写不进去就下一次再来，占位还在，这期间不会有新的发布
        await self._store.write(file.text)
        await self._restore(release.release_uuid, why)
        logger.error("告警规则没有生效，已放回上一版：%s", why)

    async def _restore(self, release_uuid: UUID, why: str) -> None:
        """库里恢复成发布之前的样子；这次的修改留成草稿。"""
        async with self._sessions() as s, s.begin():
            release = await s.scalar(
                select(Release).where(Release.release_uuid == release_uuid).with_for_update()
            )
            if release is None or release.lock is None:
                return  # 别的副本已经放回去了
            config_uuid, before = release.config_uuid, release.before
            row = await s.scalar(
                select(Config).where(Config.config_uuid == config_uuid).with_for_update()
            )
            if row is not None:
                attempted = row.live_version
                row.state, row.live_version = before["state"], before["live_version"]
                if attempted != row.live_version and attempted is not None:
                    this = _is_version(config_uuid, attempted)
                    failed = await s.scalar(select(ConfigVersion).where(*this))
                    if failed is not None:
                        if release.action == ReleaseAction.PUBLISH.value and row.draft is None:
                            row.draft = failed.definition
                        await s.delete(failed)
                if row.draft is None and not await _name_taken(s, before["name"], config_uuid):
                    row.name = before["name"]
                await self._resume(s, row)
            release.status, release.reason = ReleaseStatus.REVERTED.value, why
            release.lock, release.finished_at = None, utcnow()

    async def _resume(self, s: AsyncSession, row: Config) -> None:
        if row.state != ConfigState.ON.value or row.live_version is None:
            await self._metrics.disable(s, row.config_uuid)
            return
        old = await s.scalar(
            select(ConfigVersion).where(*_is_version(row.config_uuid, row.live_version))
        )
        if old is not None:
            await self._collect(s, row.config_uuid, old.read(), row.live_version)

    async def _finish(self, release_uuid: UUID, status: ReleaseStatus, why: str | None) -> None:
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(Release)
                .where(Release.release_uuid == release_uuid)
                .values(status=status.value, reason=why, lock=None, finished_at=utcnow())
            )

    async def _get(self, release_uuid: UUID) -> Release:
        async with self._sessions() as s:
            row = await s.scalar(select(Release).where(Release.release_uuid == release_uuid))
        if row is None:
            raise NotFound("CONFIG_NOT_FOUND", "这次发布不存在")
        return row

    async def latest(self, config_uuids: Collection[UUID]) -> dict[UUID, Release]:
        """每条配置最近一次发布。"""
        newest = (
            select(Release.id)
            .where(Release.config_uuid.in_(config_uuids))
            .distinct(Release.config_uuid)
            .order_by(Release.config_uuid, Release.id.desc())
        )
        async with self._sessions() as s:
            rows = await s.scalars(select(Release).where(Release.id.in_(newest)))
            return {r.config_uuid: r for r in rows}

    # ───────────────────────────── 对一遍

    async def keep(self) -> None:
        """Prometheus 上的不是现在这一版就重写一遍：重装过、ConfigMap 被人删改过。"""
        async with self._sessions() as s:
            if await s.scalar(select(Release.id).where(Release.lock == IN_PROGRESS)):
                return
        file = render(await self._configs.live())
        if await self.loaded_revision() != file.revision:
            logger.warning("Prometheus 上的业务规则不是现在这一版，重写一遍")
            await self._store.write(file.text)


def _is_version(config_uuid: UUID, version: int) -> tuple[ColumnElement[bool], ...]:
    return ConfigVersion.config_uuid == config_uuid, ConfigVersion.version == version


async def _name_taken(s: AsyncSession, name: str, config_uuid: UUID) -> bool:
    other = select(Config.id).where(Config.name == name, Config.config_uuid != config_uuid)
    return await s.scalar(other.limit(1)) is not None
