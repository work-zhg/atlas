from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter, Query
from pydantic import BaseModel, StringConstraints

from ...business import Business
from ...business.access import Member
from ...business.catalog import Catalog
from ...business.definition import Op, Span
from ...business.figures import figure
from ...business.model import BizAlert, BizMessage, EndReason, Notice, NoticeKind
from ...configs import Level
from ...errors import NotFound
from ...i18n import t
from ..deps import Limit, Offset, Search
from .deps import PREFIX, CategoryOut, MemberDep, category_of
from .rules import PointOut, points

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
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class SilenceOut(TypedDict):
    until: str
    by: str
    reason: str


class BizAlertRow(TypedDict):
    """value 是现在的数，恢复了的是最后一次触发时的数；object 是空的表示全企业合计。"""

    alert_uuid: UUID
    rule_uuid: UUID
    name: str
    object: str
    category: CategoryOut
    level: Level
    value: str
    condition: str
    state: AlertState
    started_at: str
    ended_at: str | None
    end_reason: EndReason | None
    data_date: str
    silence: SilenceOut | None


class BizAlertsOut(TypedDict):
    data: list[BizAlertRow]
    total: int


class SilenceChoiceOut(TypedDict):
    """days 是几天后，null 是这个月的数出完。"""

    until: str
    days: int | None


class BizAlertOut(BizAlertRow):
    metric: str
    span: Span
    silences: list[SilenceChoiceOut]


class ThresholdOut(TypedDict):
    level: Level
    op: Op
    value: float


class TrendOut(TypedDict):
    unit: str
    digits: int
    span: Span
    current: list[PointOut]
    previous: list[PointOut]
    thresholds: list[ThresholdOut]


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
    def __init__(self, business: Business) -> None:
        self._b = business
        self.router = APIRouter(prefix=PREFIX, tags=["业务告警"])
        add = self.router.add_api_route
        add("/alerts", self.list, methods=["GET"])
        add("/alerts/{alert_uuid}", self.get, methods=["GET"])
        add("/alerts/{alert_uuid}/trend", self.trend, methods=["GET"])
        add("/alerts/{alert_uuid}/notices", self.notices, methods=["GET"])
        add("/alerts/{alert_uuid}/silence", self.silence, methods=["PUT"], status_code=204)
        add("/alerts/{alert_uuid}/silence", self.unsilence, methods=["DELETE"], status_code=204)
        add("/notices/{notice_uuid}/resend", self.resend, methods=["POST"], status_code=204)

    async def _catalog(self) -> Catalog:
        return await self._b.catalogs.of((await self._b.sources.require()).provider)

    async def list(
        self,
        who: MemberDep,
        ended: bool = False,
        search: Search = "",
        category: Annotated[str, Query(max_length=40)] = "",
        level: Level | None = None,
        limit: Limit = 20,
        offset: Offset = 0,
    ) -> BizAlertsOut:
        """默认列未恢复的，严重的在前；ended=true 列已恢复的。"""
        rows, total = await self._b.alerts.page(
            who,
            ended=ended,
            search=search.strip(),
            category=category,
            level=level,
            offset=offset,
            limit=limit,
        )
        catalog = await self._catalog()
        return {"data": [self._row(who, a, catalog) for a in rows], "total": total}

    async def get(self, who: MemberDep, alert_uuid: UUID) -> BizAlertOut:
        alert = await self._b.alerts.get(who, alert_uuid)
        choices = [] if alert.ended_at else self._b.alerts.silence_choices(alert)
        return {
            **self._row(who, alert, await self._catalog()),
            "metric": alert.about["metric"],
            "span": Span(alert.about["span"]),
            "silences": [{"until": c.until.isoformat(), "days": c.days} for c in choices],
        }

    def _row(self, who: Member, alert: BizAlert, catalog: Catalog) -> BizAlertRow:
        until = self._b.alerts.silent_through(alert)
        state = AlertState.SILENCED if until else AlertState.FIRING
        unit, threshold = alert.about["unit"], alert.about["threshold"]
        return {
            "alert_uuid": alert.alert_uuid,
            "rule_uuid": alert.rule_uuid,
            "name": alert.rule_name,
            "object": alert.object_name,
            "category": category_of(who, catalog, alert.category),
            "level": Level(alert.level),
            "value": figure(alert.value, unit, alert.about["digits"]),
            "condition": _condition(Op(alert.about["op"]), figure(threshold, unit)),
            "state": AlertState.ENDED if alert.ended_at else state,
            "started_at": iso(alert.started_at),
            "ended_at": iso(alert.ended_at) if alert.ended_at else None,
            "end_reason": EndReason(alert.end_reason) if alert.end_reason else None,
            "data_date": alert.data_date.isoformat(),
            "silence": {
                "until": until.isoformat(),
                "by": alert.silenced_by or "",
                "reason": alert.silence_reason or "",
            }
            if until
            else None,
        }

    async def trend(self, who: MemberDep, alert_uuid: UUID) -> AlertTrendOut:
        """这个对象的走势。已恢复的、规则已经删了的没有，data 是 null。"""
        found = await self._b.alerts.trend(who, alert_uuid)
        if found is None:
            return {"data": None}
        return {
            "data": {
                "unit": found.unit,
                "digits": found.digits,
                "span": found.definition.span,
                "current": points(found.series.current),
                "previous": points(found.series.previous),
                "thresholds": [
                    {"level": x.level, "op": x.op, "value": x.value}
                    for x in found.definition.levels
                    if x.value is not None
                ],
            }
        }

    async def notices(
        self, who: MemberDep, alert_uuid: UUID, limit: Limit = 20, offset: Offset = 0
    ) -> NoticesOut:
        rows, total = await self._b.alerts.notices(who, alert_uuid, offset=offset, limit=limit)
        return {"data": [_notice(n, m) for n, m in rows], "total": total}

    async def silence(self, who: MemberDep, alert_uuid: UUID, body: AlertSilenceIn) -> None:
        """到 until 那天结束以前不发消息；从警告变成严重时仍然会通知。"""
        await self._b.alerts.silence(who, alert_uuid, until=body.until, reason=body.reason)

    async def unsilence(self, who: MemberDep, alert_uuid: UUID) -> None:
        await self._b.alerts.unsilence(who, alert_uuid)

    async def resend(self, who: MemberDep, notice_uuid: UUID) -> None:
        """只能重发失败的。"""
        message = await self._b.alerts.message_of(who, notice_uuid)
        if not await self._b.outbox.retry(message):
            raise NotFound("NOTICE_NOT_FOUND", t("message.notRetryable"))


def _condition(op: Op, number: str) -> str:
    if op is Op.ABOVE:
        return t("business.above", number=number)
    return t("business.below", number=number)


def _notice(notice: Notice, message: BizMessage | None) -> NoticeOut:
    if notice.message_uuid is None:
        state = NoticeState.MERGED
    else:
        state = NoticeState(message.status) if message else NoticeState.SENT
    at = message.sent_at if message and message.sent_at else notice.created_at
    return {
        "notice_uuid": notice.notice_uuid,
        "kind": NoticeKind(notice.kind),
        "level": Level(notice.level),
        "channel": notice.channel_name,
        "at": iso(at),
        "status": state,
        "error": message.problem if message and state is not NoticeState.SENT else None,
    }
