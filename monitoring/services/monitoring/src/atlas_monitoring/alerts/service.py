"""AlertService：把 Alertmanager 说的记成「一个对象的一次」。

receive   它转来一批，或者主动去问来的
settle    它说恢复了的，核对过才算完
silence   静默、取消静默
groups    现在在响的，同一条配置的归在一起

★ 「这一次」要亲眼看到数回到上限以下才算完。数断了、平台自己停过，Prometheus 那边也会说恢复；
  信了它，数一回来又是一条新的，同一件事就通知了两遍。
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from ..configs import ConfigService, Definition
from ..configs.compile import alert_labels, tree
from ..db.session import Sessions
from ..errors import Conflict, MonitoringError, NotFound
from ..metrics import MetricStore, QueryRunner, Row, Snapshot, Source, object_key
from ..rules import ExpressionError, holds
from .alertmanager import AlertmanagerClient, Incoming
from .model import Alert, AlertKind

__all__ = ["AlertGroup", "AlertService"]

logger = logging.getLogger(__name__)

#: 规则文件里给业务告警打的标签（release/rulefile.py 的 ORIGIN）
BUSINESS_ORIGIN = "business"
OPEN_BATCH = 500


@dataclass(frozen=True)
class AlertGroup:
    """同一条配置（或同名的基础告警）现在在响的全部对象。"""

    kind: AlertKind
    name: str
    config_uuid: UUID | None
    alerts: list[Alert]


@dataclass(frozen=True)
class _Seen:
    """认出来的一条：是谁的、哪个对象。"""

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
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._sessions = sessions
        self._configs = configs
        self._metrics = metrics
        self._runner = runner
        self._alertmanager = alertmanager
        self._clock = clock

    # ───────────────────────────── 收

    async def receive(self, incoming: Sequence[Incoming]) -> None:
        """同一条重复转来多少次，结果都一样。"""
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
            # 已经有没恢复的那一行，就只清掉「说恢复了」。分批插：一句 SQL 的参数个数有上限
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
                        set_={"resolved_at": None, "summary": stmt.excluded.summary},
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
        """问一遍现在在响的：补上没收到的，漏掉的「恢复了」也补上。

        ★ 静默着的恢复时 Alertmanager 不会转来，只有问才知道。
        """
        firing = await self._alertmanager.firing()
        await self.receive(firing)
        live = await self._configs.live()
        known = {seen.key for one in firing if (seen := _recognize(one, live))}
        async with self._sessions() as s:
            open_keys = set(await s.scalars(select(Alert.open_key).where(_IS_OPEN)))
        await self._mark_resolved({k for k in open_keys if k is not None} - known)

    # ───────────────────────────── 核对恢复

    async def settle(self) -> None:
        """更新在响的那几条的数；说恢复了的，核对过才结束。"""
        async with self._sessions() as s:
            alerts = [*await s.scalars(select(Alert).where(_IS_OPEN))]
        if not alerts:
            return
        now = self._clock()
        ended = [a for a in alerts if a.kind == AlertKind.BASE.value and a.resolved_at]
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
                ended += group  # 停用了、删了：规则已经不算了
                continue
            rows = await self._rows(definition, metric.snapshot() if metric else None, now)
            if rows is None:
                continue  # 数断着：什么都不能说，等它回来
            for alert in group:
                row = rows.get(object_key([d.column for d in definition.dimensions], alert.labels))
                if row is not None:
                    numbers = _numbers(definition, row)
                    # 无穷大、NaN 存不进 JSON
                    fresh[alert.alert_uuid] = {
                        k: v if v is not None and math.isfinite(v) else None
                        for k, v in numbers.items()
                    }
                if alert.resolved_at and not _still_over(definition, alert.rule_id, row):
                    ended.append(alert)
        await self._save(ended, fresh, now)

    async def _rows(
        self, definition: Definition, snapshot: Snapshot | None, now: datetime
    ) -> dict[str, Row] | None:
        """每个对象现在的数。None = 现在没有可信的数。"""
        dimensions = [d.column for d in definition.dimensions]
        if definition.source is Source.SQL:
            # ★ 只认刚跑成的，不认「顶着用」的旧数
            if snapshot is None or snapshot.failures or not snapshot.usable(now, 0):
                return None
            return {object_key(dimensions, r): r for r in snapshot.rows}
        try:
            result = await self._runner.run(
                definition.source, definition.query, value_column=definition.values[0].column
            )
        except MonitoringError as exc:
            logger.warning("「%s」这次没查到数：%s", definition.name, exc.message)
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

    # ───────────────────────────── 静默

    async def silence(
        self, alert_uuids: Collection[UUID], *, hours: int, reason: str, who: str
    ) -> None:
        """期间不发消息，页面上照样看得到。到点了、恢复了就自动结束。"""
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
            raise NotFound("ALERT_NOT_FOUND", "告警不存在")
        if any(r.ended_at for r in rows):
            raise Conflict("ALERT_ENDED", "告警已经恢复，不用静默")
        return rows

    # ───────────────────────────── 看

    async def groups(self) -> list[AlertGroup]:
        """现在在响的，最近开始的在前。总数有上限：每个对象至少占一条时间序列。"""
        async with self._sessions() as s:
            rows = await s.scalars(
                select(Alert).where(_IS_OPEN).order_by(Alert.started_at.desc(), Alert.id.desc())
            )
            found: dict[tuple[str, UUID | None, str], AlertGroup] = {}
            for row in rows:
                key = (row.kind, row.config_uuid, "" if row.config_uuid else row.name)
                group = found.setdefault(
                    key, AlertGroup(AlertKind(row.kind), row.name, row.config_uuid, [])
                )
                group.alerts.append(row)
            return [*found.values()]

    async def history(
        self, *, search: str, since: datetime, offset: int, limit: int
    ) -> tuple[list[Alert], int]:
        stmt = select(Alert).where(Alert.ended_at.is_not(None), Alert.started_at >= since)
        if search:
            stmt = stmt.where(Alert.name.icontains(search, autoescape=True))
        async with self._sessions() as s:
            total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
            rows = await s.scalars(
                stmt.order_by(Alert.started_at.desc(), Alert.id.desc()).offset(offset).limit(limit)
            )
            return [*rows], total or 0

    async def counts(self, since: datetime) -> tuple[dict[UUID, int], dict[str, int]]:
        """这段时间各触发了几次 → (业务告警按配置, 基础告警按名字)。"""
        async with self._sessions() as s:
            rows = await s.execute(
                select(Alert.config_uuid, Alert.name, func.count())
                .where(Alert.started_at >= since)
                .group_by(Alert.config_uuid, Alert.name)
            )
            configs: dict[UUID, int] = {}
            names: dict[str, int] = {}
            for config_uuid, name, count in rows:
                if config_uuid is None:
                    names[name] = count
                else:
                    # 配置改过名字，会按新旧名字分成两行
                    configs[config_uuid] = configs.get(config_uuid, 0) + count
            return configs, names


_IS_OPEN = Alert.open_key.is_not(None)


def _recognize(one: Incoming, live: dict[UUID, Definition]) -> _Seen | None:
    """live：启用着的配置。None = 认不出来。

    ★ 刚停用的也算认不出来：Prometheus 过一两分钟才换上新规则，这期间不能又记成一条新的。
    """
    name = one.labels.get("alertname", "")
    common = {
        "started_at": one.started_at,
        "summary": one.summary,
        "values": {},
        "recovery_told": False,
    }
    if one.labels.get("origin") != BUSINESS_ORIGIN:
        key = "\x1f".join(f"{k}={v}" for k, v in sorted(one.labels.items()))
        kind = AlertKind.BASE.value
        blank = {"config_uuid": None, "rule_id": None}
        return _Seen(
            f"{kind}:{key}", {**common, **blank, "kind": kind, "name": name, "labels": one.labels}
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
    """这个对象现在还超着吗。没有这一行、规则已经删了，都算不超了。"""
    rule = definition.rule(rule_id or "")
    if rule is None or row is None:
        return False
    try:
        return holds(tree(definition, rule), _numbers(definition, row))
    except ExpressionError:
        return False
