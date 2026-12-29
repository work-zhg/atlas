from __future__ import annotations

import logging
import math
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from atlas_base import dump_text, utcnow
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from ..configs import ConfigService, Definition
from ..configs.compile import alert_labels, tree
from ..db.session import Sessions
from ..errors import Conflict, MonitoringError, NotFound
from ..i18n import t
from ..metrics import (
    MetricStore,
    PrometheusClient,
    QueryRunner,
    Row,
    Snapshot,
    Source,
    object_key,
)
from ..rules import ExpressionError, holds
from .alertmanager import AlertmanagerClient, Incoming
from .model import Alert, AlertKind

__all__ = ["AlertService"]

logger = logging.getLogger(__name__)

BUSINESS_ORIGIN = "business"
OPEN_BATCH = 500


@dataclass(frozen=True)
class _Seen:
    key: str
    values: dict[str, Any]


class AlertService:
    def __init__(
        self,
        sessions: Sessions,
        *,
        configs: ConfigService,
        metrics: MetricStore,
        runner: QueryRunner,
        alertmanager: AlertmanagerClient,
        prometheus: PrometheusClient,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._sessions = sessions
        self._configs = configs
        self._metrics = metrics
        self._runner = runner
        self._alertmanager = alertmanager
        self._prometheus = prometheus
        self._clock = clock

    async def receive(self, incoming: Sequence[Incoming]) -> None:
        live = await self._configs.live()
        firing: dict[str, _Seen] = {}
        resolved: set[str] = set()
        for one in incoming:
            seen = _recognize(one, live)
            if seen is None:
                continue
            if one.firing:
                firing[seen.key] = seen
            else:
                resolved.add(seen.key)
        await self._open(list(firing.values()))
        await self._mark_resolved(resolved - firing.keys())

    async def _open(self, seen: list[_Seen]) -> None:
        if not seen:
            return
        now = utcnow()
        async with self._sessions() as s, s.begin():
            for start in range(0, len(seen), OPEN_BATCH):
                stmt = insert(Alert).values(
                    [
                        {**one.values, "open_key": one.key, "created_at": now, "updated_at": now}
                        for one in seen[start : start + OPEN_BATCH]
                    ]
                )
                await s.execute(
                    stmt.on_conflict_do_update(
                        index_elements=[Alert.open_key],
                        set_={
                            "resolved_at": None,
                            "name_text": stmt.excluded.name_text,
                            "summary": stmt.excluded.summary,
                            "summary_text": stmt.excluded.summary_text,
                            "suppressed": stmt.excluded.suppressed,
                        },
                    )
                )

    async def _mark_resolved(self, keys: Collection[str]) -> None:
        if not keys:
            return
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(Alert)
                .where(Alert.open_key.in_(keys), Alert.resolved_at.is_(None))
                .values(resolved_at=self._clock())
            )

    async def reconcile(self) -> None:
        firing = await self._alertmanager.firing()
        await self.receive(firing)
        live = await self._configs.live()
        known = {seen.key for one in firing if (seen := _recognize(one, live))}
        async with self._sessions() as s:
            open_keys = set(await s.scalars(select(Alert.open_key).where(_IS_OPEN)))
        await self._mark_resolved({k for k in open_keys if k is not None} - known)

    async def settle(self) -> None:
        async with self._sessions() as s:
            alerts = [*await s.scalars(select(Alert).where(_IS_OPEN))]
        if not alerts:
            return
        now = self._clock()
        warm = await self._warmed_up(now)
        ended = await self._base_ended(alerts) if warm else []
        by_config: dict[UUID, list[Alert]] = {}
        for alert in alerts:
            if alert.config_uuid is not None:
                by_config.setdefault(alert.config_uuid, []).append(alert)
        live = await self._configs.live()
        metrics = await self._metrics.of([*by_config])
        fresh: dict[UUID, dict[str, float | None]] = {}
        # 逐个：每条配置是各自的一句 PromQL（SQL 的不用查，结果就在库里）；只看有告警在响的那几条
        for config_uuid, group in by_config.items():
            definition = live.get(config_uuid)
            metric = metrics.get(config_uuid)
            if definition is None:
                ended += group
                continue
            if definition.source is Source.PROMQL and not warm:
                continue
            rows = await self._rows(definition, metric.snapshot() if metric else None, now)
            if rows is None:
                continue
            for alert in group:
                row = rows.get(object_key([d.column for d in definition.dimensions], alert.labels))
                if row is not None:
                    numbers = _numbers(definition, row)
                    fresh[alert.alert_uuid] = {
                        k: v if v is not None and math.isfinite(v) else None
                        for k, v in numbers.items()
                    }
                if alert.resolved_at and not _still_over(definition, alert.rule_id, row):
                    ended.append(alert)
        await self._save(ended, fresh, now)

    async def _warmed_up(self, now: datetime) -> bool:
        try:
            return await self._prometheus.warmed_up(now)
        except MonitoringError as exc:
            logger.warning("告警先保持原样：%s", exc.message)
            return False

    async def _base_ended(self, alerts: Sequence[Alert]) -> list[Alert]:
        resolved = [a for a in alerts if a.kind == AlertKind.BASE.value and a.resolved_at]
        if not resolved:
            return []
        try:
            active = await self._prometheus.active_alerts()
        except MonitoringError as exc:
            logger.warning("系统告警先保持原样：%s", exc.message)
            return []
        return [a for a in resolved if a.labels not in active]

    async def _rows(
        self, definition: Definition, snapshot: Snapshot | None, now: datetime
    ) -> dict[str, Row] | None:
        dimensions = [d.column for d in definition.dimensions]
        if definition.source is Source.SQL:
            if snapshot is None or snapshot.failures or not snapshot.usable(now, 0):
                return None
            return {object_key(dimensions, r): r for r in snapshot.rows}
        try:
            result = await self._runner.run(
                definition.source, definition.query, value_column=definition.values[0].column
            )
        except MonitoringError as exc:
            logger.warning("「%s」查询失败：%s", definition.name, exc.message)
            return None
        return {object_key(dimensions, r): r for r in result.rows}

    async def _save(
        self,
        ended: Sequence[Alert],
        fresh: dict[UUID, dict[str, float | None]],
        now: datetime,
    ) -> None:
        gone = {a.alert_uuid for a in ended}
        async with self._sessions() as s, s.begin():
            rows = await s.scalars(
                select(Alert)
                .where(Alert.alert_uuid.in_([*fresh, *gone]), _IS_OPEN)
                .with_for_update()
            )
            for row in rows:
                row.values = fresh.get(row.alert_uuid, row.values)
                if row.alert_uuid in gone:
                    row.ended_at, row.open_key = now, None
        # 逐个：Alertmanager 一条静默一个编号；只有静默着又恢复了的基础告警才有
        for alert in ended:
            if alert.silence_id and alert.silenced(now):
                await self._alertmanager.unsilence(alert.silence_id)

    async def silence(
        self, alert_uuids: Collection[UUID], *, hours: int, reason: str, who: str
    ) -> None:
        alerts = await self._open_ones(alert_uuids)
        now = self._clock()
        until = now + timedelta(hours=hours)
        ids: dict[UUID, str] = {}
        # 逐个：Alertmanager 一条静默只对一组标签；一次选的是同一条告警的几个对象
        for alert in alerts:
            if alert.kind == AlertKind.BASE.value:
                ids[alert.alert_uuid] = await self._alertmanager.silence(
                    alert.labels, start=now, end=until, who=who, reason=reason
                )
        async with self._sessions() as s, s.begin():
            for row in await s.scalars(select(Alert).where(Alert.alert_uuid.in_(alert_uuids))):
                row.silenced_until, row.silenced_by, row.silence_reason = until, who, reason
                row.silence_id = ids.get(row.alert_uuid)

    async def unsilence(self, alert_uuids: Collection[UUID]) -> None:
        alerts = await self._open_ones(alert_uuids)
        # 逐个：同上，一条静默一个编号
        for alert in alerts:
            if alert.silence_id:
                await self._alertmanager.unsilence(alert.silence_id)
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(Alert)
                .where(Alert.alert_uuid.in_(alert_uuids))
                .values(silenced_until=None, silenced_by=None, silence_reason=None, silence_id=None)
            )

    async def _open_ones(self, alert_uuids: Collection[UUID]) -> list[Alert]:
        async with self._sessions() as s:
            rows = [*await s.scalars(select(Alert).where(Alert.alert_uuid.in_(alert_uuids)))]
        if len(rows) != len(set(alert_uuids)):
            raise NotFound("ALERT_NOT_FOUND", t("alert.missing"))
        if any(r.ended_at for r in rows):
            raise Conflict("ALERT_ENDED", t("alert.alreadyResolved"))
        return rows

    async def current(self) -> list[Alert]:
        async with self._sessions() as s:
            rows = await s.scalars(
                select(Alert).where(_IS_OPEN).order_by(Alert.started_at.desc(), Alert.id.desc())
            )
            return [*rows]

    async def history(
        self, *, search: str, since: datetime, offset: int, limit: int
    ) -> tuple[list[Alert], int]:
        stmt = select(Alert).where(Alert.ended_at.is_not(None), Alert.started_at >= since)
        if search:
            others = Alert.name_text["others"].as_string()
            stmt = stmt.where(
                Alert.name.icontains(search, autoescape=True)
                | others.icontains(search, autoescape=True)
            )
        async with self._sessions() as s:
            total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
            rows = await s.scalars(
                stmt.order_by(Alert.started_at.desc(), Alert.id.desc()).offset(offset).limit(limit)
            )
            return [*rows], total or 0


_IS_OPEN = Alert.open_key.is_not(None)


def _recognize(one: Incoming, live: dict[UUID, Definition]) -> _Seen | None:
    name = one.labels.get("alertname", "")
    common = {
        "started_at": one.started_at,
        "summary": one.summary,
        "summary_text": dump_text(one.summary),
        "values": {},
        "suppressed": one.suppressed,
        "recovery_told": False,
    }
    if one.labels.get("origin") != BUSINESS_ORIGIN:
        key = "\x1f".join(f"{k}={v}" for k, v in sorted(one.labels.items()))
        kind = AlertKind.BASE.value
        blank = {"config_uuid": None, "rule_id": None}
        return _Seen(
            f"{kind}:{key}",
            {
                **common,
                **blank,
                "kind": kind,
                "name": name,
                "name_text": dump_text(one.title),
                "labels": one.labels,
            },
        )
    try:
        config_uuid = UUID(one.labels.get("config", ""))
    except ValueError:
        return None
    definition, rule_id = live.get(config_uuid), one.labels.get("rule", "")
    if definition is None:
        return None
    labels = {
        column: one.labels.get(label, "") for label, column in alert_labels(definition).items()
    }
    which = object_key([d.column for d in definition.dimensions], labels)
    return _Seen(
        f"{AlertKind.BUSINESS.value}:{config_uuid}:{rule_id}:{which}",
        {
            **common,
            "kind": AlertKind.BUSINESS.value,
            "name": definition.name,
            "name_text": None,
            "config_uuid": config_uuid,
            "rule_id": rule_id,
            "labels": labels,
        },
    )


def _numbers(definition: Definition, row: Row) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for value in definition.values:
        cell = row.get(value.column)
        out[value.column] = float(cell) if isinstance(cell, int | float) else None
    return out


def _still_over(definition: Definition, rule_id: str | None, row: Row | None) -> bool:
    rule = definition.rule(rule_id or "")
    if rule is None or row is None:
        return False
    try:
        return holds(tree(definition, rule), _numbers(definition, row))
    except ExpressionError:
        return False
