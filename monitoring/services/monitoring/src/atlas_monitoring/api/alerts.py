from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from enum import StrEnum
from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints

from ..alerts import Alert, EndReason, Notice, NoticeKind
from ..alerts.desk import AlertFilter
from ..authoring.builtin import BUILTIN
from ..errors import NotFound
from ..i18n import t
from ..notify import Message, channel_title
from ..rules import Engine, Level
from ..rules.model import split_views
from ..wiring import Monitoring
from .deps import PREFIX, Limit, MemberDep, Offset, Search, SightDep

__all__ = ["AlertRoutes"]


class AlertState(StrEnum):
    FIRING = "firing"
    SILENCED = "silenced"
    ENDED = "ended"


class NoticeState(StrEnum):
    WAITING = "waiting"
    SENT = "sent"
    PARTIAL = "partial"
    FAILED = "failed"
    MERGED = "merged"


class AlertSilenceIn(BaseModel):
    until: date
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


class SilenceOut(TypedDict):
    until: str
    by: str
    reason: str


class AlertRow(TypedDict):
    """value 是现在的数，恢复了的是最后一次触发时的数；object 是空的表示规则没有分对象。

    service 是出问题的服务，能去日志里查；不是服务的告警是 null。
    """

    alert_uuid: UUID
    rule_uuid: UUID
    name: str
    engine: Engine
    object: str
    level: Level
    value: str
    condition: str
    state: AlertState
    started_at: str
    ended_at: str | None
    end_reason: EndReason | None
    data_until: str | None
    service: str | None
    silence: SilenceOut | None


class AlertsOut(TypedDict):
    """late 是有视图到点了还没更新时，数据截至什么时候。"""

    data: list[AlertRow]
    total: int
    late: str | None


class SilenceChoiceOut(TypedDict):
    """days 是几天后，null 是到这个月月底。"""

    until: str
    days: int | None


class AlertOut(AlertRow):
    """views 是用到的数据视图的名称，监控指标的告警是空的。"""

    views: list[str]
    silences: list[SilenceChoiceOut]


class TrendPointOut(TypedDict):
    at: str
    value: float


class TrendLineOut(TypedDict):
    level: Level
    value: float


class TrendOut(TypedDict):
    """SQL 的从触发时开始记，监控指标的是最近 48 小时。"""

    title: str
    unit: str
    points: list[TrendPointOut]
    thresholds: list[TrendLineOut]


class AlertTrendOut(TypedDict):
    data: TrendOut | None


class NoticeOut(TypedDict):
    """status=merged 是这一小时的通知到了上限，合进了「另有 N 条告警」。"""

    notice_uuid: UUID
    kind: NoticeKind
    level: Level
    channel: str
    at: str
    status: NoticeState
    error: str | None


class NoticesOut(TypedDict):
    data: list[NoticeOut]
    total: int


class AlertRoutes:
    def __init__(self, app: Monitoring) -> None:
        self._app = app
        self.router = APIRouter(prefix=PREFIX, tags=["告警"])
        add = self.router.add_api_route
        add("/alerts", self.list, methods=["GET"])
        add("/alerts/{alert_uuid}", self.get, methods=["GET"])
        add("/alerts/{alert_uuid}/trend", self.trend, methods=["GET"])
        add("/alerts/{alert_uuid}/notices", self.notices, methods=["GET"])
        add("/alerts/{alert_uuid}/silence", self.silence, methods=["PUT"], status_code=204)
        add("/alerts/{alert_uuid}/silence", self.unsilence, methods=["DELETE"], status_code=204)
        add("/notices/{notice_uuid}/resend", self.resend, methods=["POST"], status_code=204)

    async def list(
        self,
        who: MemberDep,
        sight: SightDep,
        ended: bool = False,
        search: Search = "",
        level: Level | None = None,
        limit: Limit = 20,
        offset: Offset = 0,
    ) -> AlertsOut:
        """默认列未恢复的，严重的在前；ended=true 列已恢复的。"""
        wanted = AlertFilter(ended, search.strip(), level)
        rows, total = await self._app.alerts.page(sight, wanted, offset=offset, limit=limit)
        names = {n for views in sight.views for n in split_views(views)}
        late = await self._app.data.oldest_late(names) if names else None
        return {
            "data": [self._row(a) for a in rows],
            "total": total,
            "late": iso(late) if late else None,
        }

    async def get(self, who: MemberDep, sight: SightDep, alert_uuid: UUID) -> AlertOut:
        alert = await self._app.alerts.get(sight, alert_uuid)
        choices = [] if alert.ended_at else await self._app.alerts.silence_choices(alert)
        titles = await self._app.sights.titles()
        return {
            **self._row(alert),
            "views": titles.of(alert.views),
            "silences": [{"until": c.until.isoformat(), "days": c.days} for c in choices],
        }

    def _row(self, alert: Alert) -> AlertRow:
        until = self._app.alerts.silent_through(alert)
        state = AlertState.SILENCED if until else AlertState.FIRING
        service = alert.row.get("service")
        value, condition = alert.said
        return {
            "alert_uuid": alert.alert_uuid,
            "rule_uuid": alert.rule_uuid,
            "name": _NAMES.get(alert.rule_name, alert.rule_name)
            if alert.engine == Engine.PROMQL.value
            else alert.rule_name,
            "engine": Engine(alert.engine),
            "object": alert.object_name,
            "level": Level(alert.level),
            "value": value,
            "condition": condition,
            "state": AlertState.ENDED if alert.ended_at else state,
            "started_at": iso(alert.started_at),
            "ended_at": iso(alert.ended_at) if alert.ended_at else None,
            "end_reason": EndReason(alert.end_reason) if alert.end_reason else None,
            "data_until": iso(alert.data_until) if alert.data_until else None,
            "service": str(service) if service and alert.engine == Engine.PROMQL.value else None,
            "silence": {
                "until": until.isoformat(),
                "by": alert.silenced_by or "",
                "reason": alert.silence_reason or "",
            }
            if until
            else None,
        }

    async def trend(self, who: MemberDep, sight: SightDep, alert_uuid: UUID) -> AlertTrendOut:
        """这个对象的走势。那一版规则已经删了的没有，data 是 null。"""
        found = await self._app.trends.of(await self._app.alerts.get(sight, alert_uuid))
        if found is None:
            return {"data": None}
        return {
            "data": {
                "title": found.title,
                "unit": found.unit,
                "points": [{"at": iso(at), "value": value} for at, value in found.points],
                "thresholds": [{"level": x, "value": value} for x, value in found.thresholds],
            }
        }

    async def notices(
        self,
        who: MemberDep,
        sight: SightDep,
        alert_uuid: UUID,
        limit: Limit = 20,
        offset: Offset = 0,
    ) -> NoticesOut:
        rows, total = await self._app.alerts.notices(sight, alert_uuid, offset=offset, limit=limit)
        sent = await self._app.outbox.messages({n.message_uuid for n in rows if n.message_uuid})
        return {"data": [_notice(n, sent) for n in rows], "total": total}

    async def silence(
        self, who: MemberDep, sight: SightDep, alert_uuid: UUID, body: AlertSilenceIn
    ) -> None:
        """到 until 那天结束以前不发消息；从警告变成严重时仍然会通知。"""
        await self._app.alerts.silence(who, sight, alert_uuid, until=body.until, reason=body.reason)

    async def unsilence(self, who: MemberDep, sight: SightDep, alert_uuid: UUID) -> None:
        await self._app.alerts.unsilence(sight, alert_uuid)

    async def resend(self, who: MemberDep, sight: SightDep, notice_uuid: UUID) -> None:
        """只能重发失败的。"""
        message = await self._app.alerts.message_of(sight, notice_uuid)
        if not await self._app.outbox.retry(message):
            raise NotFound("NOTICE_NOT_FOUND", t("message.notRetryable"))


_NAMES: Mapping[str, str] = {str(b.name): b.name for b in BUILTIN.values()}


def _notice(notice: Notice, sent: Mapping[UUID, Message]) -> NoticeOut:
    message = sent.get(notice.message_uuid) if notice.message_uuid else None
    if notice.message_uuid is None:
        state = NoticeState.MERGED
    else:
        state = NoticeState(message.status) if message else NoticeState.SENT
    at = message.sent_at if message and message.sent_at else notice.created_at
    return {
        "notice_uuid": notice.notice_uuid,
        "kind": NoticeKind(notice.kind),
        "level": Level(notice.level),
        "channel": channel_title(notice.channel_name),
        "at": iso(at),
        "status": state,
        "error": message.problem if message and state is not NoticeState.SENT else None,
    }
