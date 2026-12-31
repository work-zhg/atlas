from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from atlas_base import uuid7
from atlas_jobs import Job, JobContext, NoParams
from atlas_tenancy import TenantSweep
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..alerts import Alert, Notice, NoticeKind, Telling, urgent
from ..db.session import Sessions
from ..i18n import t
from ..rules import Engine, Level, condition_text, facts_text
from ..rules.live import LiveRule, live_rules
from ..settings import MonitoringSettings
from .board import NotifyBoard
from .message import Item, Told, Words, compose, compose_rest
from .model import Channel, Message
from .outbox import Outbox

__all__ = ["NotifyJob", "Planner", "page_link"]

COMPANIES = 200
ALERTS = 500
AN_HOUR = timedelta(hours=1)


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
    recovered: bool


@dataclass
class _Batch:
    live: LiveRule
    alerts: list[Alert] = field(default_factory=list)
    notices: list[Notice] = field(default_factory=list)


class Planner:
    def __init__(
        self, sessions: Sessions, *, settings: MonitoringSettings, clock: Callable[[], datetime]
    ) -> None:
        self._sessions = sessions
        self._settings = settings
        self._telling = Telling(settings)
        self._clock = clock

    async def plan(self) -> None:
        await TenantSweep.each(self._due, self._plan)

    async def _due(self) -> list[tuple[UUID, UUID]]:
        async with self._sessions() as s:
            rows = await s.scalars(
                select(Alert.tenant_uuid)
                .where(Alert.tell_at <= self._clock())
                .distinct()
                .limit(COMPANIES)
            )
            return [(tenant, tenant) for tenant in rows]

    async def _plan(self, tenant: UUID) -> None:
        now = self._clock()
        async with self._sessions() as s, s.begin():
            rows = await s.scalars(
                select(Alert)
                .where(Alert.tell_at <= now)
                .order_by(Alert.id)
                .limit(ALERTS)
                .with_for_update(skip_locked=True)
            )
            await self._put(s, await self._gather(s, [*rows], now), now)

    async def _gather(
        self, s: AsyncSession, alerts: Sequence[Alert], now: datetime
    ) -> dict[_Key, _Batch]:
        lives = await live_rules(s, {a.rule_uuid for a in alerts})
        channels = {c.channel_uuid: c for c in await s.scalars(select(Channel))}
        told = await _told_channels(s, [a.alert_uuid for a in alerts if a.ended_at is not None])
        batches: dict[_Key, _Batch] = {}
        for alert in alerts:
            live = lives.get(alert.rule_uuid)
            alert.tell_at = self._telling.at(alert, live.definition, now) if live else None
            if live is None or alert.tell_at is None or alert.tell_at > now:
                continue
            kind = self._telling.kind(alert, live.definition, now)
            if kind is None:
                continue
            wanted = _targets(alert, live, kind, told[alert.alert_uuid])
            by_alertmanager = live.builtin_code is not None
            usable = [
                channels[c]
                for c in wanted
                if c in channels and not (by_alertmanager and channels[c].fixed)
            ]
            for channel in usable:
                recovered = kind is NoticeKind.RECOVERED
                key = _Key(alert.rule_uuid, channel.channel_uuid, alert.level, recovered)
                batch = batches.setdefault(key, _Batch(live))
                batch.alerts.append(alert)
                batch.notices.append(
                    Notice(
                        alert_uuid=alert.alert_uuid,
                        channel_uuid=channel.channel_uuid,
                        channel_name=channel.name,
                        kind=kind.value,
                        level=alert.level,
                        created_at=now,
                    )
                )
            self._telling.told(alert, live.definition, kind, now)
        return batches

    async def _put(self, s: AsyncSession, batches: dict[_Key, _Batch], now: datetime) -> None:
        sent = await s.scalar(
            select(func.count())
            .select_from(Message)
            .where(Message.created_at > now - AN_HOUR, Message.combined.is_(False))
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
            said = compose(
                _told(key, batch),
                self._telling.zone,
                page_link(self._settings, *(a.alert_uuid for a in batch.alerts)),
            )
            message = _message(key.channel_uuid, names[key.channel_uuid], said, now)
            message.rule_uuid, message.level = key.rule_uuid, key.level
            message.recovery, message.objects = key.recovered, len(batch.alerts)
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
                select(Message.channel_uuid).where(
                    Message.created_at > now - AN_HOUR, Message.combined.is_(True)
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


def _targets(
    alert: Alert, live: LiveRule, kind: NoticeKind, told: Sequence[UUID]
) -> Sequence[UUID]:
    d = live.definition
    if kind is NoticeKind.RECOVERED:
        return [*dict.fromkeys(told)]
    if kind is NoticeKind.FIRED and alert.told_hits:
        before = {*d.targets(alert.told_hits)}
        return [c for c in d.targets(alert.hits) if c not in before]
    return d.targets(alert.hits)


def _told(key: _Key, batch: _Batch) -> Told:
    d = batch.live.definition
    alerts = batch.alerts if key.recovered else urgent(batch.live, batch.alerts)
    items = [
        Item(a.object_name, facts_text(d, a.row) if key.recovered else a.said[0]) for a in alerts
    ]
    hits = {i for a in alerts for i in a.hits if i < len(d.conditions)}
    promql = alerts[0].engine == Engine.PROMQL.value
    untils = [a.data_until for a in alerts if a.data_until is not None]
    return Told(
        rule=alerts[0].rule_name,
        level=Level(key.level),
        items=items,
        conditions=[]
        if key.recovered
        else [condition_text(d, d.conditions[i]) for i in sorted(hits)],
        since=min(a.started_at for a in alerts) if promql and not key.recovered else None,
        until=None if promql else max(untils, default=None),
        recovered=key.recovered,
    )


def _message(channel_uuid: UUID, name: str, said: Words, now: datetime) -> Message:
    return Message(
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


class NotifyJob(Job):
    type = "monitoring.notify"
    description = t("job.notify")

    def __init__(self, planner: Planner, outbox: Outbox, board: NotifyBoard) -> None:
        self._planner = planner
        self._outbox = outbox
        self._board = board

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self._planner.plan()
        await self._outbox.deliver()
        await self._board.refresh()
