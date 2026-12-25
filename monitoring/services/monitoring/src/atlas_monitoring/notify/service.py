"""NotifyService：该通知谁、什么时候再提醒，存下来，再发。

plan      在响的逐条对路由，到了该发的时候就存一条消息；恢复了的，告诉收过「严重」的人
deliver   把存下的发出去；没成就过一会儿再试

★ 先存再发，存消息和记「通知过谁」在同一个事务里：发到一半重启了，起来接着发，不漏也不重。
★ 一批只发一条：同一条配置、同一个收的人，这一轮该发的对象写在一条消息里。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from atlas_base import utcnow, uuid7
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
    compose,
    routes_for,
)
from ..db.session import Sessions
from ..settings import MonitoringSettings, day_hours
from .model import Channel, Delivery, MessageStatus, Outgoing
from .senders import Sender, SendFailed

__all__ = ["FailureBoard", "NotifyService", "Told"]

logger = logging.getLogger(__name__)

_AGAIN = {Repeat.HOURLY: timedelta(hours=1), Repeat.DAILY: timedelta(days=1)}
#: 第几次没发出去，隔多久再试；用完了就不试了（一共约 9 小时）
BACKOFF = [timedelta(minutes=m) for m in (0.5, 1, 2, 5, 10, 15, 30, 60, 60, 60, 60, 60, 60, 60, 60)]
#: 领走以后多久没有结果，就当那个副本死了
LEASE = timedelta(minutes=5)
BATCH = 20
#: 恢复通知一次最多处理几个对象
RECOVERED_BATCH = 500
#: 刚收到的告警还没有数（AlertSync 每半分钟填一次）：最多等这么久，等不到就不带数发出去
WAIT_NUMBERS = timedelta(seconds=60)


@dataclass
class _Batch:
    """同一条配置发给同一个收的人的一条消息。"""

    definition: Definition
    channel: Channel
    level: Level
    config_uuid: UUID
    alerts: list[Alert] = field(default_factory=list)
    deliveries: list[Delivery] = field(default_factory=list)


@dataclass(frozen=True)
class Told:
    """通知过谁，那一条消息发出去了没有。"""

    delivery: Delivery
    status: MessageStatus


class FailureBoard(Collector):
    """连着几次没发出去，给「业务告警失灵」那条基础告警用。"""

    def __init__(self) -> None:
        self._failures: dict[str, int] = {}

    def replace(self, failures: dict[str, int]) -> None:
        self._failures = failures

    def describe(self) -> Iterable[Metric]:
        return ()

    def collect(self) -> Iterable[Metric]:
        family = GaugeMetricFamily(
            "notify_consecutive_failures", "一个通知渠道连着几次没发出去", labels=["channel"]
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

    # ───────────────────────────── 存

    async def plan(self) -> None:
        now = self._clock()
        live = await self._configs.live()
        async with self._sessions() as s, s.begin():
            channels = {c.channel_uuid: c for c in await s.scalars(select(Channel))}
            fixed = next((c for c in channels.values() if c.fixed), None)
            if fixed is None:
                return  # 启动时才建；还没建好就等下一轮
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
        # ★ 锁住再看：多副本同时跑，也不会给同一个对象存两条
        rows = await s.scalars(
            select(Alert)
            .where(
                Alert.kind == AlertKind.BUSINESS.value,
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
        batches: dict[tuple[UUID, str], _Batch] = {}
        for alert in alerts:
            definition = live.get(alert.config_uuid) if alert.config_uuid else None
            if definition is None or alert.config_uuid is None:
                continue
            if not alert.values and now < alert.created_at + WAIT_NUMBERS:
                continue
            for route in routes_for(definition, alert.rule_id or "", alert.labels):
                # 渠道刚被删掉的，也发给运维群：不能没人收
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
                    (alert.config_uuid, key),
                    _Batch(definition, channel, route.level, alert.config_uuid),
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
                Alert.kind == AlertKind.BUSINESS.value,
                Alert.ended_at.is_not(None),
                Alert.recovery_told.is_(False),
            )
            .order_by(Alert.id)
            .limit(RECOVERED_BATCH)
            .with_for_update(skip_locked=True)
        )
        alerts = {a.alert_uuid: a for a in rows}
        batches: dict[tuple[UUID, str], _Batch] = {}
        for told in await s.scalars(
            select(Delivery)
            .where(Delivery.alert_uuid.in_([*alerts]), Delivery.level == Level.CRITICAL.value)
            .order_by(Delivery.id)
        ):
            alert = alerts[told.alert_uuid]
            # 停用、删除的配置不说恢复：没有人看到数回去了
            definition = live.get(alert.config_uuid) if alert.config_uuid else None
            channel = channels.get(told.channel_uuid)
            if definition is None or alert.config_uuid is None or channel is None:
                continue
            if alert.silenced(now):
                continue
            batches.setdefault(
                (alert.config_uuid, told.route_key),
                _Batch(definition, channel, Level.CRITICAL, alert.config_uuid),
            ).alerts.append(alert)
        for alert in alerts.values():
            alert.recovery_told = True
        self._put(s, batches.values(), now, recovered=True)

    def _put(
        self, s: AsyncSession, batches: Iterable[_Batch], now: datetime, *, recovered: bool
    ) -> None:
        page = self._settings.page_url.rstrip("/")
        for batch in batches:
            message = compose(
                batch.definition,
                [Firing(a.rule_id or "", a.labels, a.values) for a in batch.alerts],
                batch.level,
                link=f"{page}/alerts" if page else "",
                recovered=recovered,
            )
            message_uuid = uuid7()
            for delivery in batch.deliveries:
                delivery.message_uuid = message_uuid
            s.add(
                Outgoing(
                    message_uuid=message_uuid,
                    channel_uuid=batch.channel.channel_uuid,
                    channel_name=batch.channel.name,
                    config_uuid=batch.config_uuid,
                    level=batch.level.value,
                    recovery=recovered,
                    title=message.title,
                    body=message.body,
                    objects=len(batch.alerts),
                    next_try_at=now,
                )
            )

    # ───────────────────────────── 发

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
        error, partial = None, False
        if channel is None:
            error = "通知渠道已经删除"
        else:
            try:
                await self._sender.send(channel, Message(row.title, row.body))
            except SendFailed as exc:
                error, partial = exc.reason, exc.partial
            except Exception:
                logger.exception("通知「%s」没发出去", row.title)
                error = "平台内部出错，请看日志"
        now = self._clock()
        attempts = row.attempts + 1
        status, again = MessageStatus.SENT, now
        if partial:
            status = MessageStatus.PARTIAL
        elif error is not None:
            left = channel is not None and attempts <= len(BACKOFF)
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
                    next_try_at=again,
                    error=error,
                    sent_at=now if out else None,
                    updated_at=now,
                )
            )
            if channel is not None:
                told = {"failures": 0, "last_error": error, "last_sent_at": now}
                missed = {"failures": Channel.failures + 1, "last_error": error}
                await s.execute(
                    update(Channel)
                    .where(Channel.channel_uuid == channel.channel_uuid)
                    .values(updated_at=now, **(told if out else missed))
                )
        if error is not None:
            logger.warning("通知「%s」发给 %s：%s", row.title, row.channel_name, error)

    async def _report(self) -> None:
        async with self._sessions() as s:
            rows = await s.execute(select(Channel.name, Channel.failures))
            self.board.replace({name: failures for name, failures in rows})

    # ───────────────────────────── 看

    async def messages(
        self, *, search: str, status: Sequence[MessageStatus], offset: int, limit: int
    ) -> tuple[list[Outgoing], int]:
        stmt = select(Outgoing)
        if search:
            stmt = stmt.where(Outgoing.title.icontains(search, autoescape=True))
        if status:
            stmt = stmt.where(Outgoing.status.in_([x.value for x in status]))
        async with self._sessions() as s:
            total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
            rows = await s.scalars(stmt.order_by(Outgoing.id.desc()).offset(offset).limit(limit))
            return [*rows], total or 0

    async def retry(self, message_uuid: UUID) -> bool:
        """没发出去的再发一次。返回有没有这样一条。"""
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
            row.next_try_at = self._clock()
            return True

    async def told(self, alert_uuids: Sequence[UUID]) -> dict[UUID, list[Told]]:
        """这几个对象通知过谁、发出去了没有。"""
        async with self._sessions() as s:
            rows = await s.execute(
                select(Delivery, Outgoing.status)
                .outerjoin(Outgoing, Outgoing.message_uuid == Delivery.message_uuid)
                .where(Delivery.alert_uuid.in_(alert_uuids))
                .order_by(Delivery.id)
            )
            found: dict[UUID, list[Told]] = {}
            for delivery, status in rows:
                # 消息过了保留期已经清掉：早就发完了
                one = Told(delivery, MessageStatus(status or MessageStatus.SENT))
                found.setdefault(delivery.alert_uuid, []).append(one)
            return found
