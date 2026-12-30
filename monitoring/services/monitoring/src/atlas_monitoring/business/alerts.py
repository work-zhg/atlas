from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..configs import Level
from ..db.session import Sessions
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..settings import MonitoringSettings
from .access import Member
from .catalog import CatalogBook, spoken
from .definition import RuleDef, Span
from .evaluate import live_rules
from .hours import allowed_from
from .measuring import Series
from .model import BizAlert, BizMessage, Notice
from .numbers import Numbers
from .query import month_start
from .readings import Readings
from .sources import SourceService
from .telling import due

__all__ = ["AlertDesk", "SilenceChoice", "Trend"]

SILENCE_DAYS_MAX = 32


@dataclass(frozen=True)
class SilenceChoice:
    until: date
    days: int | None


@dataclass(frozen=True)
class Trend:
    definition: RuleDef
    unit: str
    digits: int
    day: date
    series: Series


class AlertDesk:
    def __init__(
        self,
        sessions: Sessions,
        *,
        sources: SourceService,
        catalogs: CatalogBook,
        readings: Readings,
        settings: MonitoringSettings,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._sources = sources
        self._catalogs = catalogs
        self._readings = readings
        self._settings = settings
        self._clock = clock

    async def page(
        self,
        who: Member,
        *,
        ended: bool,
        search: str,
        category: str,
        level: Level | None,
        offset: int,
        limit: int,
    ) -> tuple[list[BizAlert], int]:
        stmt = select(BizAlert).where(BizAlert.category.in_(who.sees))
        if ended:
            stmt = stmt.where(BizAlert.ended_at.is_not(None))
        else:
            stmt = stmt.where(BizAlert.ended_at.is_(None))
        if search:
            stmt = stmt.where(
                BizAlert.rule_name.icontains(search, autoescape=True)
                | BizAlert.object_name.icontains(search, autoescape=True)
            )
        if category:
            stmt = stmt.where(BizAlert.category == category)
        if level is not None:
            stmt = stmt.where(BizAlert.level == level.value)
        worst = case((BizAlert.level == Level.CRITICAL.value, 0), else_=1)
        order = (
            (BizAlert.ended_at.desc(), BizAlert.id.desc())
            if ended
            else (worst, BizAlert.started_at.desc(), BizAlert.id.desc())
        )
        async with self._sessions() as s:
            total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
            rows = await s.scalars(stmt.order_by(*order).offset(offset).limit(limit))
            return [*rows], total or 0

    async def of_rule(
        self, rule_uuid: UUID, *, since: datetime, limit: int
    ) -> tuple[list[BizAlert], int]:
        mine = select(BizAlert).where(BizAlert.rule_uuid == rule_uuid)
        worst = case((BizAlert.level == Level.CRITICAL.value, 0), else_=1)
        async with self._sessions() as s:
            ringing = await s.scalars(
                mine.where(BizAlert.open_key.is_not(None))
                .order_by(worst, BizAlert.started_at.desc(), BizAlert.id.desc())
                .limit(limit)
            )
            began = await s.scalar(
                select(func.count()).select_from(
                    mine.where(BizAlert.started_at >= since).subquery()
                )
            )
            return [*ringing], began or 0

    async def get(self, who: Member, alert_uuid: UUID) -> BizAlert:
        async with self._sessions() as s:
            return await _find(s, who, alert_uuid)

    async def notices(
        self, who: Member, alert_uuid: UUID, *, offset: int, limit: int
    ) -> tuple[list[tuple[Notice, BizMessage | None]], int]:
        stmt = select(Notice).where(Notice.alert_uuid == alert_uuid)
        async with self._sessions() as s:
            await _find(s, who, alert_uuid)
            total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
            rows = [*await s.scalars(stmt.order_by(Notice.id.desc()).offset(offset).limit(limit))]
            wanted = [n.message_uuid for n in rows if n.message_uuid]
            found = await s.scalars(select(BizMessage).where(BizMessage.message_uuid.in_(wanted)))
            messages = {m.message_uuid: m for m in found}
            return [(n, messages.get(n.message_uuid) if n.message_uuid else None) for n in rows], (
                total or 0
            )

    async def trend(self, who: Member, alert_uuid: UUID) -> Trend | None:
        async with self._sessions() as s:
            alert = await _find(s, who, alert_uuid)
            d = await _definition(s, alert)
        if d is None or alert.ended_at is not None:
            return None
        source = await self._sources.require()
        catalog = await self._catalogs.of(source.provider)
        found = catalog.find(d.metric)
        if found is None:
            return None
        async with self._readings.open(source) as db:
            numbers = Numbers(db, catalog)
            day = await numbers.day(found.table)
            if day is None:
                return None
            series = await numbers.trace(d, found, day, alert.object_key)
        return Trend(d, spoken(found.metric.unit), found.metric.digits, day, series)

    def silence_choices(self, alert: BizAlert) -> list[SilenceChoice]:
        today = self._today()
        if alert.about.get("span") != Span.MONTH.value:
            return [SilenceChoice(today + timedelta(days=n), n) for n in (1, 3, 7)]
        after = month_start(month_start(alert.data_date) + timedelta(days=32))
        month_end = [SilenceChoice(after, None)] if after >= today else []
        return [*month_end, *(SilenceChoice(today + timedelta(days=n), n) for n in (3, 7))]

    def _today(self) -> date:
        return self._clock().astimezone(ZoneInfo(self._settings.timezone)).date()

    def silent_through(self, alert: BizAlert) -> date | None:
        if alert.silenced_until is None or not alert.silenced(self._clock()):
            return None
        until = alert.silenced_until.astimezone(ZoneInfo(self._settings.timezone))
        return (until - timedelta(seconds=1)).date()

    async def silence(self, who: Member, alert_uuid: UUID, *, until: date, reason: str) -> None:
        today = self._today()
        if not today <= until <= today + timedelta(days=SILENCE_DAYS_MAX):
            raise Invalid("SILENCE_INVALID", t("business.badSilence", count=SILENCE_DAYS_MAX))
        end = datetime.combine(until + timedelta(days=1), time(), ZoneInfo(self._settings.timezone))
        async with self._sessions() as s, s.begin():
            alert = await self._open(s, who, alert_uuid)
            alert.silenced_until, alert.silenced_level = end, alert.level
            alert.silenced_by, alert.silence_reason = who.name, reason
            alert.tell_at = None

    async def unsilence(self, who: Member, alert_uuid: UUID) -> None:
        now = self._clock()
        async with self._sessions() as s, s.begin():
            alert = await self._open(s, who, alert_uuid)
            alert.silenced_until = alert.silenced_level = None
            alert.silenced_by = alert.silence_reason = None
            d = await _definition(s, alert)
            if d is not None and due(alert, d, now) is not None:
                alert.tell_at = allowed_from(now, d.window, self._settings)

    async def _open(self, s: AsyncSession, who: Member, alert_uuid: UUID) -> BizAlert:
        alert = await _find(s, who, alert_uuid, lock=True)
        who.must_manage(alert.category)
        if alert.ended_at is not None:
            raise Conflict("ALERT_ENDED", t("alert.alreadyResolved"))
        return alert

    async def message_of(self, who: Member, notice_uuid: UUID) -> UUID:
        async with self._sessions() as s:
            notice = await s.scalar(select(Notice).where(Notice.notice_uuid == notice_uuid))
            if notice is None:
                raise NotFound("NOTICE_NOT_FOUND", t("message.notRetryable"))
            alert = await _find(s, who, notice.alert_uuid)
        who.must_manage(alert.category)
        if notice.message_uuid is None:
            raise NotFound("NOTICE_NOT_FOUND", t("message.notRetryable"))
        return notice.message_uuid


async def _find(s: AsyncSession, who: Member, alert_uuid: UUID, *, lock: bool = False) -> BizAlert:
    stmt = select(BizAlert).where(BizAlert.alert_uuid == alert_uuid)
    alert = await s.scalar(stmt.with_for_update() if lock else stmt)
    if alert is None or alert.category not in who.sees:
        raise NotFound("ALERT_NOT_FOUND", t("alert.missing"))
    return alert


async def _definition(s: AsyncSession, alert: BizAlert) -> RuleDef | None:
    return next((x.definition for x in await live_rules(s, [alert.rule_uuid])), None)
