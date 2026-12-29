from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from uuid import UUID

from atlas_base import said, utcnow
from sqlalchemy import and_, delete, func, select
from sqlalchemy.exc import IntegrityError

from ..db.session import Sessions
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..metrics import (
    MetricSpec,
    MetricStore,
    PrometheusClient,
    QueryResult,
    QueryRunner,
    Row,
    Source,
)
from ..rules import ExpressionError, holds
from ..settings import MonitoringSettings
from .compile import alert_expression, condition_text, tree
from .definition import Definition, Level, Problem, Rule, problems, routes_for
from .message import Firing, Message, compose
from .model import Config, ConfigState, ConfigVersion

__all__ = ["ConfigService", "Preview", "RoutePreview", "RulePreview", "spec_of"]

BACKTEST = timedelta(days=7)
BACKTEST_STEP_S = 300


def spec_of(definition: Definition) -> MetricSpec:
    return MetricSpec(
        definition.query,
        tuple(d.column for d in definition.dimensions),
        tuple(v.column for v in definition.values),
        definition.every_minutes,
    )


@dataclass(frozen=True)
class RulePreview:
    rule_id: str
    text: str
    error: str | None = None
    firing: list[int] = field(default_factory=list)
    past_week: int | None = None


@dataclass(frozen=True)
class RoutePreview:
    channel_uuid: UUID | None
    level: Level
    objects: int
    message: Message


@dataclass(frozen=True)
class Preview:
    result: QueryResult
    problems: list[Problem]
    rules: list[RulePreview]
    routes: list[RoutePreview]
    series: int
    series_of_others: int


class ConfigService:
    def __init__(
        self,
        sessions: Sessions,
        runner: QueryRunner,
        metrics: MetricStore,
        settings: MonitoringSettings,
    ) -> None:
        self._sessions = sessions
        self._runner = runner
        self._metrics = metrics
        self._settings = settings

    async def page(self, *, search: str, offset: int, limit: int) -> tuple[list[Config], int]:
        stmt = select(Config)
        if search:
            stmt = stmt.where(Config.name.icontains(search, autoescape=True))
        async with self._sessions() as s:
            total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
            rows = await s.scalars(stmt.order_by(Config.id.desc()).offset(offset).limit(limit))
            return [*rows], total or 0

    async def get(self, config_uuid: UUID) -> Config:
        async with self._sessions() as s:
            row = await s.scalar(select(Config).where(Config.config_uuid == config_uuid))
        if row is None:
            raise NotFound("CONFIG_NOT_FOUND", t("rule.missing"))
        return row

    async def live(self, config_uuids: Collection[UUID] | None = None) -> dict[UUID, Definition]:
        stmt = select(ConfigVersion).join(
            Config,
            and_(
                Config.config_uuid == ConfigVersion.config_uuid,
                Config.live_version == ConfigVersion.version,
            ),
        )
        if config_uuids is None:
            stmt = stmt.where(Config.state == ConfigState.ON.value)
        else:
            stmt = stmt.where(Config.config_uuid.in_(config_uuids))
        async with self._sessions() as s:
            rows = await s.scalars(stmt.order_by(ConfigVersion.config_uuid))
            return {v.config_uuid: v.read() for v in rows}

    async def versions(
        self, config_uuid: UUID, *, offset: int, limit: int
    ) -> tuple[list[ConfigVersion], int]:
        stmt = select(ConfigVersion).where(ConfigVersion.config_uuid == config_uuid)
        async with self._sessions() as s:
            total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
            rows = await s.scalars(
                stmt.order_by(ConfigVersion.version.desc()).offset(offset).limit(limit)
            )
            return [*rows], total or 0

    async def version(self, config_uuid: UUID, version: int) -> ConfigVersion:
        async with self._sessions() as s:
            row = await s.scalar(
                select(ConfigVersion).where(
                    ConfigVersion.config_uuid == config_uuid, ConfigVersion.version == version
                )
            )
        if row is None:
            raise NotFound("VERSION_NOT_FOUND", t("rule.noVersion", version=version))
        return row

    async def using_channel(self, channel_uuid: UUID) -> list[str]:
        async with self._sessions() as s:
            configs = [*await s.scalars(select(Config).order_by(Config.id))]
        live = await self.live([c.config_uuid for c in configs])
        found = []
        for config in configs:
            both = (live.get(config.config_uuid), config.draft_definition)
            if any(r.channel_uuid == channel_uuid for d in both if d for r in d.routes):
                found.append(config.name)
        return found

    async def create(self, definition: Definition, who: str) -> Config:
        self._named(definition)
        row = Config(name=definition.name, draft=definition.model_dump(mode="json"), updated_by=who)
        try:
            async with self._sessions() as s, s.begin():
                s.add(row)
        except IntegrityError as exc:
            raise self._taken(definition) from exc
        return row

    async def save(self, config_uuid: UUID, definition: Definition, who: str) -> Config:
        self._named(definition)
        try:
            async with self._sessions() as s, s.begin():
                row = await s.scalar(
                    select(Config).where(Config.config_uuid == config_uuid).with_for_update()
                )
                if row is None:
                    raise NotFound("CONFIG_NOT_FOUND", t("rule.missing"))
                row.name = definition.name
                row.draft = definition.model_dump(mode="json")
                row.updated_by = who
        except IntegrityError as exc:
            raise self._taken(definition) from exc
        return row

    async def discard(self, config_uuid: UUID, who: str) -> None:
        live = (await self.live([config_uuid])).get(config_uuid)
        if live is None:
            raise Conflict("CONFIG_STATE", t("rule.neverPublished"))
        async with self._sessions() as s, s.begin():
            row = await s.scalar(
                select(Config).where(Config.config_uuid == config_uuid).with_for_update()
            )
            if row is not None:
                row.name, row.draft, row.updated_by = live.name, None, who

    async def delete(self, config_uuid: UUID) -> None:
        async with self._sessions() as s, s.begin():
            row = await s.scalar(
                select(Config).where(Config.config_uuid == config_uuid).with_for_update()
            )
            if row is None:
                raise NotFound("CONFIG_NOT_FOUND", t("rule.missing"))
            if row.state == ConfigState.ON.value:
                raise Conflict("CONFIG_RUNNING", t("rule.disableFirst"))
            await s.execute(delete(ConfigVersion).where(ConfigVersion.config_uuid == config_uuid))
            await s.delete(row)

    @staticmethod
    def _named(definition: Definition) -> None:
        if not definition.name:
            raise Invalid("CONFIG_INVALID", t("rule.enterName"), problems=[])

    @staticmethod
    def _taken(definition: Definition) -> Conflict:
        return Conflict("NAME_TAKEN", t("rule.nameTaken", name=definition.name))

    async def preview(
        self, definition: Definition, channels: Collection[UUID], *, backtest: bool = False
    ) -> Preview:
        found = problems(definition, channels)
        value = definition.values[0].column if definition.values else "value"
        result = await self._runner.run(definition.source, definition.query, value_column=value)
        rows: list[Row] = []
        if result.rows or definition.source is Source.SQL:
            try:
                rows = spec_of(definition).shape(result)
            except Invalid as exc:
                found.append(Problem("query", exc.message))
        rules = [self._try_rule(definition, rule, rows) for rule in definition.rules]
        if backtest and definition.source is Source.PROMQL and not found:
            rules = await self._backtest(definition, rules)
        sql = definition.source is Source.SQL
        return Preview(
            result=result,
            problems=found,
            rules=rules,
            routes=self._deliveries(definition, rules, rows),
            series=len(rows) * len(definition.values) if sql else 0,
            series_of_others=await self._metrics.series_of_others(None) if sql else 0,
        )

    @staticmethod
    def _try_rule(definition: Definition, rule: Rule, rows: Sequence[Row]) -> RulePreview:
        try:
            node, text = tree(definition, rule), condition_text(definition, rule)
        except ExpressionError as exc:
            return RulePreview(rule.id, "", said(exc))
        return RulePreview(
            rule.id, text, firing=[i for i, row in enumerate(rows) if holds(node, _numbers(row))]
        )

    async def _backtest(
        self, definition: Definition, rules: list[RulePreview]
    ) -> list[RulePreview]:
        prometheus: PrometheusClient = self._runner.prometheus
        end = utcnow()
        done: list[RulePreview] = []
        # 逐个：每条规则是各自的一句 PromQL；一条配置最多 20 条，多半一两条
        for rule, shown in zip(definition.rules, rules, strict=True):
            series = await prometheus.matrix(
                alert_expression(definition, rule, UUID(int=0)),
                start=end - BACKTEST,
                end=end,
                step_s=BACKTEST_STEP_S,
            )
            times = sum(_episodes(at, rule.hold_minutes * 60) for _, at in series)
            done.append(RulePreview(shown.rule_id, shown.text, None, shown.firing, past_week=times))
        return done

    @staticmethod
    def _deliveries(
        definition: Definition, rules: Sequence[RulePreview], rows: Sequence[Row]
    ) -> list[RoutePreview]:
        groups: dict[str, tuple[UUID | None, Level, list[Firing]]] = {}
        dimensions = [d.column for d in definition.dimensions]
        for rule in rules:
            for i in rule.firing:
                labels = {d: str(rows[i][d]) for d in dimensions}
                firing = Firing(rule.rule_id, labels, _numbers(rows[i]))
                for route in routes_for(definition, rule.rule_id, labels):
                    group = groups.setdefault(route.key, (route.channel_uuid, route.level, []))
                    group[2].append(firing)
        return [
            RoutePreview(channel, level, len(firings), compose(definition, firings, level))
            for channel, level, firings in groups.values()
        ]


def _numbers(row: Row) -> dict[str, float | None]:
    return {k: float(v) for k, v in row.items() if isinstance(v, int | float)}


def _episodes(at: Sequence[float], hold_s: int) -> int:
    count, start, last = 0, 0.0, None
    counted = False
    for moment in at:
        if last is None or moment - last > BACKTEST_STEP_S:
            start, counted = moment, False
        if not counted and moment - start >= hold_s:
            count, counted = count + 1, True
        last = moment
    return count
