from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_jobs import Job, JobContext, NoParams
from atlas_tenancy import SystemReason, TenantScope, TenantSweep
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..configs import Level, Message
from ..db.session import Sessions
from ..i18n import t
from ..notify import MessageStatus, Outbox, Outgoing
from ..settings import MonitoringSettings
from .catalog import Catalog, CatalogBook, Found
from .definition import RuleDef
from .evaluate import live_rules
from .hours import allowed_from
from .message import compose_alerts, compose_rest
from .model import BizAlert, BizChannel, BizMessage, EndReason, Notice, NoticeKind, Source
from .telling import due

__all__ = ["BizNotifyJob", "Planner", "TenantOutbox", "page_link"]

COMPANIES = 200
ALERTS = 500
AN_HOUR = timedelta(hours=1)
PLATFORM_FIRST = timedelta(minutes=1)


def page_link(settings: MonitoringSettings, *alerts: UUID) -> str:
    page = settings.biz_page_url.rstrip("/")
    if not page:
        return ""
    return f"{page}/alerts?id={alerts[0]}" if len(alerts) == 1 else f"{page}/alerts"


@dataclass(frozen=True)
class _Key:
    rule_uuid: UUID
    channel_uuid: UUID
    level: str
    end_reason: str | None


@dataclass
class _Batch:
    definition: RuleDef
    found: Found
    alerts: list[BizAlert] = field(default_factory=list)
    notices: list[Notice] = field(default_factory=list)


class Planner:
    def __init__(
        self,
        sessions: Sessions,
        *,
        catalogs: CatalogBook,
        settings: MonitoringSettings,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._catalogs = catalogs
        self._settings = settings
        self._clock = clock

    async def plan(self) -> None:
        await TenantSweep.each(self._due, self._plan)

    async def _due(self) -> list[tuple[UUID, UUID]]:
        async with self._sessions() as s:
            rows = await s.scalars(
                select(BizAlert.tenant_uuid)
                .where(BizAlert.tell_at <= self._clock())
                .distinct()
                .limit(COMPANIES)
            )
            return [(tenant, tenant) for tenant in rows]

    async def _plan(self, tenant: UUID) -> None:
        now = self._clock()
        async with self._sessions() as s, s.begin():
            source = await s.scalar(select(Source).with_for_update())
            rows = await s.scalars(
                select(BizAlert)
                .where(BizAlert.tell_at <= now)
                .order_by(BizAlert.id)
                .limit(ALERTS)
                .with_for_update()
            )
            alerts = [*rows]
            catalog = await self._catalogs.of(source.provider) if source else Catalog.empty()
            await self._put(s, await self._gather(s, alerts, catalog, now), now)

    async def _gather(
        self, s: AsyncSession, alerts: Sequence[BizAlert], catalog: Catalog, now: datetime
    ) -> dict[_Key, _Batch]:
        lives = {
            x.rule_uuid: x.definition for x in await live_rules(s, [*{a.rule_uuid for a in alerts}])
        }
        channels = {c.channel_uuid: c for c in await s.scalars(select(BizChannel))}
        told = await _told_channels(s, [a.alert_uuid for a in alerts if a.ended_at is not None])
        batches: dict[_Key, _Batch] = {}
        for alert in alerts:
            alert.tell_at = None
            d = lives.get(alert.rule_uuid)
            found = catalog.find(d.metric) if d is not None else None
            kind = due(alert, d, now) if d is not None else None
            if d is None or found is None or kind is None:
                continue
            if (when := allowed_from(now, d.window, self._settings)) > now:
                alert.tell_at = when
                continue
            if kind is NoticeKind.RECOVERED:
                wanted = told[alert.alert_uuid]
            else:
                wanted = [c for x in d.levels if x.level.value == alert.level for c in x.channels]
            usable = [channels[c] for c in dict.fromkeys(wanted) if c in channels]
            if not usable:
                continue
            for channel in usable:
                ended = alert.end_reason if kind is NoticeKind.RECOVERED else None
                key = _Key(alert.rule_uuid, channel.channel_uuid, alert.level, ended)
                batch = batches.setdefault(key, _Batch(d, found))
                batch.alerts.append(alert)
                batch.notices.append(
                    Notice(
                        alert_uuid=alert.alert_uuid,
                        channel_uuid=channel.channel_uuid,
                        channel_name=channel.name,
                        kind=kind.value,
                        level=alert.level,
                    )
                )
            _mark(alert, kind)
        return batches

    async def _put(self, s: AsyncSession, batches: dict[_Key, _Batch], now: datetime) -> None:
        sent = await s.scalar(
            select(func.count())
            .select_from(BizMessage)
            .where(BizMessage.created_at > now - AN_HOUR, BizMessage.combined.is_(False))
        )
        room = self._settings.biz_notices_per_hour - (sent or 0)
        rest: Counter[UUID] = Counter()
        names: dict[UUID, str] = {}
        ordered = sorted(batches.items(), key=lambda kv: kv[0].level != Level.CRITICAL.value)
        for key, batch in ordered:
            s.add_all(batch.notices)
            names[key.channel_uuid] = batch.notices[0].channel_name
            if room <= 0:
                rest[key.channel_uuid] += len(batch.alerts)
                continue
            room -= 1
            said = self._said(key, batch)
            message = _message(key.channel_uuid, names[key.channel_uuid], said, now)
            message.rule_uuid, message.level = key.rule_uuid, key.level
            message.recovery, message.objects = key.end_reason is not None, len(batch.alerts)
            s.add(message)
            for notice in batch.notices:
                notice.message_uuid = message.message_uuid
        if rest:
            await self._put_rest(s, rest, names, now)

    async def _put_rest(
        self, s: AsyncSession, rest: Counter[UUID], names: dict[UUID, str], now: datetime
    ) -> None:
        already = {
            *await s.scalars(
                select(BizMessage.channel_uuid).where(
                    BizMessage.created_at > now - AN_HOUR, BizMessage.combined.is_(True)
                )
            )
        }
        for channel_uuid, count in rest.items():
            if channel_uuid in already:
                continue
            said = compose_rest(count, page_link(self._settings))
            message = _message(channel_uuid, names[channel_uuid], said, now)
            message.level, message.combined, message.objects = Level.WARNING.value, True, count
            s.add(message)

    def _said(self, key: _Key, batch: _Batch) -> Message:
        link = page_link(self._settings, *(a.alert_uuid for a in batch.alerts))
        ended = EndReason(key.end_reason) if key.end_reason else None
        return compose_alerts(batch.definition, batch.found, batch.alerts, link=link, ended=ended)


def _message(channel_uuid: UUID, name: str, said: Message, now: datetime) -> BizMessage:
    return BizMessage(
        message_uuid=uuid7(),
        channel_uuid=channel_uuid,
        channel_name=name,
        recovery=False,
        combined=False,
        heading=said.title,
        words=said.body,
        next_try_at=now,
        created_at=now,
    )


def _mark(alert: BizAlert, kind: NoticeKind) -> None:
    alert.told_level, alert.told_on = alert.level, alert.data_date
    alert.reminders = alert.reminders + 1 if kind is NoticeKind.REMINDER else 0


async def _told_channels(s: AsyncSession, alerts: Sequence[UUID]) -> dict[UUID, list[UUID]]:
    rows = await s.execute(
        select(Notice.alert_uuid, Notice.channel_uuid)
        .where(Notice.alert_uuid.in_(alerts), Notice.kind != NoticeKind.RECOVERED.value)
        .order_by(Notice.id)
    )
    found: dict[UUID, list[UUID]] = defaultdict(list)
    for alert_uuid, channel_uuid in rows:
        found[alert_uuid].append(channel_uuid)
    return found


class TenantOutbox(Outbox[BizMessage]):
    def _everyone(self) -> AbstractContextManager[Any]:
        return TenantScope.system(SystemReason.SWEEP)

    def _within(self, row: BizMessage) -> AbstractContextManager[Any]:
        return TenantScope.enter(row.tenant_uuid)


class BizNotifyJob(Job):
    type = "monitoring.business-notify"
    description = t("job.notifyBusiness")

    def __init__(
        self,
        planner: Planner,
        outbox: TenantOutbox,
        sessions: Sessions,
        clock: Callable[[], datetime],
    ) -> None:
        self._planner = planner
        self._outbox = outbox
        self._sessions = sessions
        self._clock = clock

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._planner.plan()
        if not await self._platform_waiting():
            await self._outbox.deliver()

    async def _platform_waiting(self) -> bool:
        now = self._clock()
        async with self._sessions() as s:
            found = await s.scalar(
                select(Outgoing.id)
                .where(
                    Outgoing.status == MessageStatus.WAITING.value,
                    Outgoing.next_try_at <= now,
                    Outgoing.next_try_at > now - PLATFORM_FIRST,
                )
                .limit(1)
            )
        return found is not None
