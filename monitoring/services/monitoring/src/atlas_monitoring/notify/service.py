from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from atlas_base import dump_text, load_text, utcnow, uuid7
from prometheus_client.core import GaugeMetricFamily, Metric
from prometheus_client.registry import Collector
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..alerts import Alert, AlertKind
from ..configs import (
    ConfigService,
    Definition,
    Firing,
    Hours,
    Level,
    Message,
    Repeat,
    Route,
    SystemFiring,
    compose,
    compose_system,
    routes_for,
)
from ..db.session import Sessions
from ..i18n import t
from ..settings import MonitoringSettings, day_hours
from .model import Channel, Delivery, MessageStatus, Outgoing, SystemAlerts
from .senders import Sender, SendFailed

__all__ = ["FailureBoard", "NotifyService", "Told"]

logger = logging.getLogger(__name__)

_AGAIN = {Repeat.HOURLY: timedelta(hours=1), Repeat.DAILY: timedelta(days=1)}
BACKOFF = [timedelta(minutes=m) for m in (0.5, 1, 2, 5, 10, 15, 30, 60, 60, 60, 60, 60, 60, 60, 60)]
LEASE = timedelta(minutes=5)
ASK_AGAIN = timedelta(seconds=30)
BATCH = 20
RECOVERED_BATCH = 500
WAIT_NUMBERS = timedelta(seconds=60)
WAIT_SYSTEM = timedelta(seconds=30)
_SYSTEM_ROUTES = {
    Level.CRITICAL: (Repeat.HOURLY, Hours.ANY),
    Level.WARNING: (Repeat.DAILY, Hours.DAY),
}
_ACCEPTS = {
    SystemAlerts.NONE: frozenset[Level](),
    SystemAlerts.CRITICAL: frozenset({Level.CRITICAL}),
    SystemAlerts.ALL: frozenset(Level),
}


@dataclass
class _Batch:
    definition: Definition | None
    channel: Channel
    level: Level
    alerts: list[Alert] = field(default_factory=list)
    deliveries: list[Delivery] = field(default_factory=list)


@dataclass(frozen=True)
class Told:
    delivery: Delivery
    status: MessageStatus
    error: str | None


class FailureBoard(Collector):
    def __init__(self) -> None:
        self._failures: dict[str, int] = {}

    def replace(self, failures: dict[str, int]) -> None:
        self._failures = failures

    def describe(self) -> Iterable[Metric]:
        return ()

    def collect(self) -> Iterable[Metric]:
        family = GaugeMetricFamily(
            "notify_consecutive_failures", "通知渠道连续发送失败次数", labels=["channel"]
        )
        for name, count in self._failures.items():
            family.add_metric([name], count)
        yield family


class NotifyService:
    def __init__(
        self,
        sessions: Sessions,
        *,
        configs: ConfigService,
        sender: Sender,
        settings: MonitoringSettings,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._sessions = sessions
        self._configs = configs
        self._sender = sender
        self._settings = settings
        self._clock = clock
        self.board = FailureBoard()

    async def plan(self) -> None:
        now = self._clock()
        live = await self._configs.live()
        async with self._sessions() as s, s.begin():
            channels = {c.channel_uuid: c for c in await s.scalars(select(Channel))}
            fixed = next((c for c in channels.values() if c.fixed), None)
            if fixed is None:
                return
            await self._plan_firing(s, now, live, channels, fixed)
            await self._plan_recovered(s, now, live, channels)

    async def _plan_firing(
        self,
        s: AsyncSession,
        now: datetime,
        live: dict[UUID, Definition],
        channels: dict[UUID, Channel],
        fixed: Channel,
    ) -> None:
        rows = await s.scalars(
            select(Alert)
            .where(
                Alert.open_key.is_not(None),
                Alert.resolved_at.is_(None),
                or_(Alert.silenced_until.is_(None), Alert.silenced_until <= now),
            )
            .order_by(Alert.id)
            .with_for_update(skip_locked=True)
        )
        alerts = [*rows]
        told = {
            (d.alert_uuid, d.route_key): d
            for d in await s.scalars(
                select(Delivery).where(Delivery.alert_uuid.in_([a.alert_uuid for a in alerts]))
            )
        }
        batches: dict[tuple[UUID | str, str], _Batch] = {}
        for alert in alerts:
            definition = live.get(alert.config_uuid) if alert.config_uuid else None
            if alert.kind == AlertKind.BASE.value:
                routes = _system_routes(alert, channels.values(), now)
            else:
                routes = _business_routes(alert, definition, now)
            for route in routes:
                channel = channels.get(route.channel_uuid or fixed.channel_uuid, fixed)
                key = f"{channel.channel_uuid}:{route.level.value}"
                last = told.get((alert.alert_uuid, key))
                if not self._due(route, last, now):
                    continue
                if last is None:
                    last = Delivery(
                        alert_uuid=alert.alert_uuid,
                        route_key=key,
                        channel_uuid=channel.channel_uuid,
                        level=route.level.value,
                    )
                    s.add(last)
                    told[(alert.alert_uuid, key)] = last
                last.last_at = now
                batch = batches.setdefault(
                    (alert.config_uuid or alert.name, key),
                    _Batch(definition, channel, route.level),
                )
                batch.alerts.append(alert)
                batch.deliveries.append(last)
        self._put(s, batches.values(), now, recovered=False)

    def _due(self, route: Route, last: Delivery | None, now: datetime) -> bool:
        if last is not None:
            again = _AGAIN.get(route.repeat)
            if again is None or now < last.last_at + again:
                return False
        return route.hours is Hours.ANY or self._daytime(now)

    def _daytime(self, now: datetime) -> bool:
        start, end = day_hours(self._settings.notify_hours)
        return start <= now.astimezone(ZoneInfo(self._settings.timezone)).time() < end

    async def _plan_recovered(
        self,
        s: AsyncSession,
        now: datetime,
        live: dict[UUID, Definition],
        channels: dict[UUID, Channel],
    ) -> None:
        rows = await s.scalars(
            select(Alert)
            .where(
                Alert.ended_at.is_not(None),
                Alert.recovery_told.is_(False),
            )
            .order_by(Alert.id)
            .limit(RECOVERED_BATCH)
            .with_for_update(skip_locked=True)
        )
        alerts = {a.alert_uuid: a for a in rows}
        batches: dict[tuple[UUID | str, str], _Batch] = {}
        for told in await s.scalars(
            select(Delivery)
            .where(Delivery.alert_uuid.in_([*alerts]), Delivery.level == Level.CRITICAL.value)
            .order_by(Delivery.id)
        ):
            alert = alerts[told.alert_uuid]
            definition = live.get(alert.config_uuid) if alert.config_uuid else None
            channel = channels.get(told.channel_uuid)
            if channel is None or (definition is None and alert.kind != AlertKind.BASE.value):
                continue
            if alert.silenced(now):
                continue
            batches.setdefault(
                (alert.config_uuid or alert.name, told.route_key),
                _Batch(definition, channel, Level.CRITICAL),
            ).alerts.append(alert)
        for alert in alerts.values():
            alert.recovery_told = True
        self._put(s, batches.values(), now, recovered=True)

    def _put(
        self, s: AsyncSession, batches: Iterable[_Batch], now: datetime, *, recovered: bool
    ) -> None:
        for batch in batches:
            message = self._compose(batch, recovered=recovered)
            message_uuid = uuid7()
            for delivery in batch.deliveries:
                delivery.message_uuid = message_uuid
            s.add(
                Outgoing(
                    message_uuid=message_uuid,
                    channel_uuid=batch.channel.channel_uuid,
                    channel_name=batch.channel.name,
                    config_uuid=batch.alerts[0].config_uuid,
                    level=batch.level.value,
                    recovery=recovered,
                    heading=message.title,
                    words=message.body,
                    objects=len(batch.alerts),
                    next_try_at=now,
                )
            )

    def _compose(self, batch: _Batch, *, recovered: bool) -> Message:
        page = self._settings.page_url.rstrip("/")
        link = f"{page}/alerts" if page else ""
        if batch.definition is None:
            return compose_system(
                batch.alerts[0].title,
                [SystemFiring(a.said, a.started_at) for a in batch.alerts],
                batch.level,
                timezone=ZoneInfo(self._settings.timezone),
                link=link,
                recovered=recovered,
            )
        return compose(
            batch.definition,
            [Firing(a.rule_id or "", a.labels, a.values) for a in batch.alerts],
            batch.level,
            link=link,
            recovered=recovered,
        )

    async def deliver(self) -> None:
        now = self._clock()
        async with self._sessions() as s, s.begin():
            rows = await s.scalars(
                select(Outgoing)
                .where(Outgoing.status == MessageStatus.WAITING.value, Outgoing.next_try_at <= now)
                .order_by(Outgoing.next_try_at, Outgoing.id)
                .limit(BATCH)
                .with_for_update(skip_locked=True)
            )
            claimed = [*rows]
            for row in claimed:
                row.next_try_at = now + LEASE
            channels = {c.channel_uuid: c for c in await s.scalars(select(Channel))}
        # 逐个：每条消息发给各自的群或邮箱，没有批量的接口
        for message in claimed:
            await self._send(message, channels.get(message.channel_uuid))
        await self._report()

    async def _send(self, row: Outgoing, channel: Channel | None) -> None:
        error: str | None = None
        partial, final, refused = False, False, False
        if channel is None:
            error = t("delivery.channelGone")
        else:
            try:
                key = f"{row.message_uuid}:{row.round}"
                await self._sender.send(channel, Message(row.heading, row.words), key)
            except SendFailed as exc:
                if exc.pending:
                    await self._ask_later(row, exc.reason)
                    return
                error, partial, final = exc.reason, exc.partial, exc.final
                refused = exc.refused
            except Exception:
                logger.exception("通知「%s」没发出去", row.title)
                error = t("system.internal")
        now = self._clock()
        attempts = row.attempts + 1
        status, again = MessageStatus.SENT, now
        if partial:
            status = MessageStatus.PARTIAL
        elif error is not None:
            left = channel is not None and not final and attempts <= len(BACKOFF)
            status = MessageStatus.WAITING if left else MessageStatus.FAILED
            again = now + BACKOFF[attempts - 1] if left else now
        out = status in (MessageStatus.SENT, MessageStatus.PARTIAL)
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(Outgoing)
                .where(Outgoing.message_uuid == row.message_uuid)
                .values(
                    status=status.value,
                    attempts=attempts,
                    round=Outgoing.round + (1 if refused else 0),
                    next_try_at=again,
                    error=error,
                    error_text=dump_text(error),
                    sent_at=now if out else None,
                    updated_at=now,
                )
            )
            if channel is not None:
                failed = {"last_error": error, "last_error_text": dump_text(error)}
                told = {"failures": 0, "last_sent_at": now, **failed}
                missed = {"failures": Channel.failures + 1, **failed}
                await s.execute(
                    update(Channel)
                    .where(Channel.channel_uuid == channel.channel_uuid)
                    .values(updated_at=now, **(told if out else missed))
                )
        if error is not None:
            logger.warning("通知「%s」发给 %s：%s", row.title, row.channel_name, error)

    async def _ask_later(self, row: Outgoing, reason: str) -> None:
        now = self._clock()
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(Outgoing)
                .where(Outgoing.message_uuid == row.message_uuid)
                .values(
                    next_try_at=now + ASK_AGAIN,
                    error=reason,
                    error_text=dump_text(reason),
                    updated_at=now,
                )
            )

    async def _report(self) -> None:
        async with self._sessions() as s:
            rows = await s.execute(select(Channel.name, Channel.failures))
            self.board.replace({name: failures for name, failures in rows})

    async def messages(
        self, *, search: str, status: Sequence[MessageStatus], offset: int, limit: int
    ) -> tuple[list[Outgoing], int]:
        stmt = select(Outgoing)
        if search:
            name = Outgoing.title_text["params"]["name"].as_string()
            stmt = stmt.where(
                Outgoing.title.icontains(search, autoescape=True)
                | name.icontains(search, autoescape=True)
            )
        if status:
            stmt = stmt.where(Outgoing.status.in_([x.value for x in status]))
        async with self._sessions() as s:
            total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
            rows = await s.scalars(stmt.order_by(Outgoing.id.desc()).offset(offset).limit(limit))
            return [*rows], total or 0

    async def retry(self, message_uuid: UUID) -> bool:
        async with self._sessions() as s, s.begin():
            row = await s.scalar(
                select(Outgoing)
                .where(
                    Outgoing.message_uuid == message_uuid,
                    Outgoing.status == MessageStatus.FAILED.value,
                )
                .with_for_update()
            )
            if row is None:
                return False
            row.status, row.attempts = MessageStatus.WAITING.value, 0
            row.round += 1
            row.next_try_at = self._clock()
            return True

    async def told(self, alert_uuids: Sequence[UUID]) -> dict[UUID, list[Told]]:
        async with self._sessions() as s:
            rows = await s.execute(
                select(Delivery, Outgoing.status, Outgoing.error, Outgoing.error_text)
                .outerjoin(Outgoing, Outgoing.message_uuid == Delivery.message_uuid)
                .where(Delivery.alert_uuid.in_(alert_uuids))
                .order_by(Delivery.id)
            )
            found: dict[UUID, list[Told]] = {}
            for delivery, status, error, error_text in rows:
                why = load_text(error_text, error)
                one = Told(delivery, MessageStatus(status or MessageStatus.SENT), why)
                found.setdefault(delivery.alert_uuid, []).append(one)
            return found


def _business_routes(alert: Alert, definition: Definition | None, now: datetime) -> list[Route]:
    if definition is None or (not alert.values and now < alert.created_at + WAIT_NUMBERS):
        return []
    return routes_for(definition, alert.rule_id or "", alert.labels)


def _system_routes(alert: Alert, channels: Iterable[Channel], now: datetime) -> list[Route]:
    severity = alert.labels.get("severity", "")
    if alert.suppressed or severity not in Level or now < alert.created_at + WAIT_SYSTEM:
        return []
    level = Level(severity)
    repeat, hours = _SYSTEM_ROUTES[level]
    return [
        Route(channel_uuid=c.channel_uuid, level=level, repeat=repeat, hours=hours)
        for c in channels
        if level in _ACCEPTS[SystemAlerts(c.system_alerts)]
    ]
