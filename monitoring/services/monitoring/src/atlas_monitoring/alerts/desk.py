from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Select, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Member
from ..db.session import Sessions
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..rules import Engine, Level
from ..rules.live import live_rules
from ..rules.versions import version_of
from ..settings import MonitoringSettings
from ..sight import Sight
from .alertmanager import AlertmanagerClient
from .model import Alert, Notice
from .telling import Telling

__all__ = ["AlertDesk", "AlertFilter", "SilenceChoice"]

SILENCE_DAYS_MAX = 32


@dataclass(frozen=True)
class SilenceChoice:
    until: date
    days: int | None


@dataclass(frozen=True)
class AlertFilter:
    ended: bool = False
    search: str = ""
    level: Level | None = None
    rule_uuid: UUID | None = None

    def narrow(self, stmt: Select[Any]) -> Select[Any]:
        stmt = stmt.where(Alert.ended_at.is_not(None) if self.ended else Alert.ended_at.is_(None))
        if self.search:
            stmt = stmt.where(
                Alert.rule_name.icontains(self.search, autoescape=True)
                | Alert.object_name.icontains(self.search, autoescape=True)
            )
        if self.level is not None:
            stmt = stmt.where(Alert.level == self.level.value)
        if self.rule_uuid is not None:
            stmt = stmt.where(Alert.rule_uuid == self.rule_uuid)
        return stmt


class AlertDesk:
    def __init__(
        self,
        sessions: Sessions,
        *,
        alertmanager: AlertmanagerClient,
        settings: MonitoringSettings,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._alertmanager = alertmanager
        self._telling = Telling(settings)
        self._clock = clock

    async def page(
        self, sight: Sight, wanted: AlertFilter, *, offset: int, limit: int
    ) -> tuple[list[Alert], int]:
        stmt = wanted.narrow(select(Alert).where(sight.where(Alert.engine, Alert.views)))
        worst = case((Alert.level == Level.CRITICAL.value, 0), else_=1)
        order = (
            (Alert.ended_at.desc(), Alert.id.desc())
            if wanted.ended
            else (worst, Alert.started_at.desc(), Alert.id.desc())
        )
        async with self._sessions() as s:
            total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
            rows = await s.scalars(stmt.order_by(*order).offset(offset).limit(limit))
            return [*rows], total or 0

    async def began(self, rule_uuid: UUID, since: datetime) -> int:
        async with self._sessions() as s:
            found = await s.scalar(
                select(func.count())
                .select_from(Alert)
                .where(Alert.rule_uuid == rule_uuid, Alert.started_at >= since)
            )
        return found or 0

    async def get(self, sight: Sight, alert_uuid: UUID) -> Alert:
        async with self._sessions() as s:
            return await _find(s, sight, alert_uuid)

    async def notices(
        self, sight: Sight, alert_uuid: UUID, *, offset: int, limit: int
    ) -> tuple[list[Notice], int]:
        stmt = select(Notice).where(Notice.alert_uuid == alert_uuid)
        async with self._sessions() as s:
            await _find(s, sight, alert_uuid)
            total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
            rows = await s.scalars(stmt.order_by(Notice.id.desc()).offset(offset).limit(limit))
            return [*rows], total or 0

    async def message_of(self, sight: Sight, notice_uuid: UUID) -> UUID:
        async with self._sessions() as s:
            notice = await s.scalar(select(Notice).where(Notice.notice_uuid == notice_uuid))
            if notice is None or notice.message_uuid is None:
                raise NotFound("NOTICE_NOT_FOUND", t("message.notRetryable"))
            await _find(s, sight, notice.alert_uuid)
        return notice.message_uuid

    async def silence_choices(self, alert: Alert) -> list[SilenceChoice]:
        today = self.today()
        async with self._sessions() as s:
            version = await version_of(s, alert.rule_uuid, alert.version)
        monthly = version is not None and _by_month(version.read().query)
        days = [SilenceChoice(today + timedelta(days=n), n) for n in (1, 3, 7)]
        if not monthly:
            return days
        end = (today.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        return [SilenceChoice(end, None), *days[1:]]

    def today(self) -> date:
        return self._clock().astimezone(self._telling.zone).date()

    def silent_through(self, alert: Alert) -> date | None:
        if alert.silenced_until is None or not alert.silenced(self._clock()):
            return None
        until = alert.silenced_until.astimezone(self._telling.zone)
        return (until - timedelta(seconds=1)).date()

    async def silence(
        self, who: Member, sight: Sight, alert_uuid: UUID, *, until: date, reason: str
    ) -> None:
        today, now = self.today(), self._clock()
        if not today <= until <= today + timedelta(days=SILENCE_DAYS_MAX):
            raise Invalid("SILENCE_INVALID", t("silence.badDate", count=SILENCE_DAYS_MAX))
        end = datetime.combine(until + timedelta(days=1), time(), self._telling.zone)
        alert = await self.get(sight, alert_uuid)
        ids: list[str] = []
        if alert.engine == Engine.PROMQL.value and alert.ended_at is None:
            await self._lift(alert.silence_ids)
            labels = {"rule": str(alert.rule_uuid)} | {
                k: str(v) for k, v in alert.row.items() if isinstance(v, str)
            }
            ids.append(
                await self._alertmanager.silence(
                    labels, start=now, end=end, who=who.name, reason=reason or t("silence.byPage")
                )
            )
        async with self._sessions() as s, s.begin():
            alert = await self._open(s, sight, alert_uuid)
            alert.silenced_until, alert.silenced_level = end, alert.level
            alert.silenced_by, alert.silence_reason = who.name, reason
            alert.silence_ids, alert.tell_at = ids, end

    async def unsilence(self, sight: Sight, alert_uuid: UUID) -> None:
        now = self._clock()
        async with self._sessions() as s, s.begin():
            alert = await self._open(s, sight, alert_uuid)
            held = [*alert.silence_ids]
            alert.silenced_until = alert.silenced_level = None
            alert.silenced_by = alert.silence_reason = None
            alert.silence_ids = []
            live = (await live_rules(s, [alert.rule_uuid])).get(alert.rule_uuid)
            if live is not None:
                self._telling.plan(alert, live.definition, now)
        await self._lift(held)

    async def _lift(self, silence_ids: list[str]) -> None:
        # 逐个：Alertmanager 一条静默一个编号；一条告警最多一个
        for silence_id in silence_ids:
            await self._alertmanager.unsilence(silence_id)

    async def _open(self, s: AsyncSession, sight: Sight, alert_uuid: UUID) -> Alert:
        alert = await _find(s, sight, alert_uuid, lock=True)
        if alert.ended_at is not None:
            raise Conflict("ALERT_ENDED", t("alert.alreadyResolved"))
        return alert


def _by_month(query: str) -> bool:
    return re.search(r"DATE_TRUNC\(\s*['\"]month", query, re.IGNORECASE) is not None


async def _find(s: AsyncSession, sight: Sight, alert_uuid: UUID, *, lock: bool = False) -> Alert:
    stmt = select(Alert).where(Alert.alert_uuid == alert_uuid)
    alert = await s.scalar(stmt.with_for_update() if lock else stmt)
    if alert is None or not sight.sees(alert):
        raise NotFound("ALERT_NOT_FOUND", t("alert.missing"))
    return alert
