from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime
from uuid import UUID

from atlas_jobs import Job, JobContext, NoParams
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import select

from ..db.session import Sessions
from ..errors import MonitoringError
from ..i18n import t
from ..metrics import PrometheusClient
from ..rules import Engine, Rule, RuleState, object_key, object_name
from ..rules.engines import RuleQueries
from ..rules.live import LiveRule, live_rules
from ..settings import MonitoringSettings
from .alertmanager import AlertmanagerClient, Incoming
from .judging import Judge, Reading, label_columns, readings
from .model import Alert, current_alerts
from .telling import Telling

__all__ = ["AlertIntake", "AlertSync"]

logger = logging.getLogger(__name__)


class AlertIntake:
    def __init__(
        self,
        sessions: Sessions,
        *,
        alertmanager: AlertmanagerClient,
        prometheus: PrometheusClient,
        queries: RuleQueries,
        settings: MonitoringSettings,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._alertmanager = alertmanager
        self._prometheus = prometheus
        self._queries = queries
        self._telling = Telling(settings)
        self._clock = clock

    async def sync(self) -> None:
        firing: dict[UUID, list[Incoming]] = defaultdict(list)
        for one in await self._alertmanager.firing():
            firing[one.rule_uuid].append(one)
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as s:
                ringing = await s.scalars(
                    select(Alert.rule_uuid)
                    .where(Alert.open_key.is_not(None), Alert.engine == Engine.PROMQL.value)
                    .distinct()
                )
                wanted = {*firing, *ringing}
                lives = await live_rules(s, wanted) if wanted else {}
        if not lives:
            return
        warm = await self._warmed_up()
        # 逐个：每条规则是各自的一句 PromQL；只看有告警在响的那几条
        for live in lives.values():
            if live.on:
                with TenantScope.enter(live.tenant_uuid):
                    await self._one(live, firing[live.rule_uuid], warm=warm)

    async def _warmed_up(self) -> bool:
        try:
            return await self._prometheus.warmed_up(self._clock())
        except MonitoringError as exc:
            logger.warning("告警先保持原样：%s", exc.message)
            return False

    async def _now(self, live: LiveRule) -> dict[str, Reading] | None:
        try:
            table = await self._queries.promql(live.definition.query)
        except MonitoringError as exc:
            logger.warning("「%s」查询失败：%s", live.name, exc.message)
            return None
        return {r.key: r for r in readings(live, table)}

    async def _one(self, live: LiveRule, firing: Sequence[Incoming], *, warm: bool) -> None:
        current = await self._now(live)
        fired = _fired(live, firing, current or {})
        now = self._clock()
        async with self._sessions() as s, s.begin():
            rule = await s.scalar(
                select(Rule).where(Rule.rule_uuid == live.rule_uuid).with_for_update()
            )
            if (
                rule is None
                or rule.state != RuleState.ON.value
                or rule.live_version != live.version
            ):
                return
            found = await s.scalars(current_alerts(live.rule_uuid, now))
            settled = [
                a
                for a in found
                if a.object_key in fired
                or a.open_key is None
                or (warm and current is not None and not _still_over(a, current))
            ]
            given = [*fired.values()]
            if current is not None:
                given += [replace(r, hits=()) for key, r in current.items() if key not in fired]
            moves = Judge(live, Engine.PROMQL, now).step(given, settled)
            for alert in moves.all:
                self._telling.plan(alert, live.definition, now)
            s.add_all(moves.opened)


def _still_over(alert: Alert, current: dict[str, Reading]) -> bool:
    reading = current.get(alert.object_key)
    return reading is not None and bool(reading.hits)


def _fired(
    live: LiveRule, firing: Sequence[Incoming], current: dict[str, Reading]
) -> dict[str, Reading]:
    conditions = range(len(live.definition.conditions))
    grouped: dict[str, list[Incoming]] = defaultdict(list)
    for one in firing:
        if one.hit in conditions:
            grouped[object_key(label_columns(one.labels), one.labels)].append(one)
    out = {}
    for key, group in grouped.items():
        labels, known = group[0].labels, current.get(key)
        columns = label_columns(labels)
        out[key] = Reading(
            key,
            object_name(columns, labels),
            known.row if known else {**labels},
            tuple(sorted({one.hit for one in group})),
            since=min(one.started_at for one in group),
            suppressed=all(one.suppressed for one in group),
        )
    return out


class AlertSync(Job):
    type = "monitoring.alerts"
    description = t("job.syncAlerts")

    def __init__(self, intake: AlertIntake) -> None:
        self._intake = intake

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        try:
            await self._intake.sync()
        except MonitoringError as exc:
            logger.warning("这次没和 Alertmanager 对上：%s", exc.message)
