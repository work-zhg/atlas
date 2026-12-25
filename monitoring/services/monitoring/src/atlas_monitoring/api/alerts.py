"""/ops/v1/monitoring/alerts、/messages：在响的、以前的、发过的通知；静默。值班的人用。"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field, StringConstraints

from ..alerts import Alert, AlertGroup, AlertKind
from ..configs import Definition, Level
from ..configs.message import object_name
from ..errors import NotFound
from ..notify import MessageStatus, Outgoing, Told
from ..rules.text import amount
from ..wiring import Monitoring
from .configs import _conditions
from .deps import PREFIX, Limit, Offset, Operator, Search, verified

__all__ = ["AlertRoutes"]


class SilenceIn(BaseModel):
    alert_uuids: Annotated[list[UUID], Field(min_length=1, max_length=200)]
    hours: Annotated[int, Field(ge=1, le=168)]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class UnsilenceIn(BaseModel):
    alert_uuids: Annotated[list[UUID], Field(min_length=1, max_length=200)]


class SilenceOut(TypedDict):
    until: str
    by: str
    reason: str


class ToldOut(TypedDict):
    channel: str
    level: Level
    at: str
    #: 发出去了没有：存下要发的不等于收到了
    status: MessageStatus


class AlertObject(TypedDict):
    alert_uuid: UUID
    #: 「企业甲 / 模型 A」；基础告警是服务、实例这些标签
    name: str
    rule: str
    #: 「模型费用 8,030 元」
    values: list[str]
    started_at: str
    ended_at: str | None
    silence: SilenceOut | None
    told: list[ToldOut]


class AlertGroupOut(TypedDict):
    kind: AlertKind
    name: str
    config_uuid: UUID | None
    summary: str
    #: 基础告警的级别；业务告警的级别跟着收的人走，这里是空的
    level: str
    #: 哪个服务的，去日志查询时带过去
    service: str
    conditions: list[str]
    started_at: str
    objects: list[AlertObject]


class AlertsOut(TypedDict):
    data: list[AlertGroupOut]
    total: int


class PastAlert(AlertObject):
    kind: AlertKind
    title: str
    config_uuid: UUID | None


class PastAlertsOut(TypedDict):
    data: list[PastAlert]
    total: int


class MessageOut(TypedDict):
    message_uuid: UUID
    title: str
    body: str
    channel: str
    level: Level
    recovery: bool
    objects: int
    status: MessageStatus
    attempts: int
    error: str | None
    created_at: str
    sent_at: str | None


class MessagesOut(TypedDict):
    data: list[MessageOut]
    total: int


class AlertRoutes:
    def __init__(self, monitoring: Monitoring) -> None:
        self._m = monitoring
        self.router = APIRouter(prefix=PREFIX, dependencies=[verified])
        add = self.router.add_api_route
        add("/alerts", self.current, methods=["GET"])
        add("/alerts/history", self.history, methods=["GET"])
        add("/alerts/unsilence", self.unsilence, methods=["POST"], status_code=204)
        add("/messages", self.messages, methods=["GET"])
        add("/messages/{message_uuid}/retry", self.retry, methods=["POST"], status_code=204)
        add("/alerts/silence", self.silence, methods=["POST"], status_code=204)

    async def current(self) -> AlertsOut:
        """在响的不分页：每个对象至少占一条时间序列，总数有上限。"""
        m = self._m
        groups = await m.alerts.groups()
        shown = await self._shown([a for g in groups for a in g.alerts])
        live = await m.configs.live([g.config_uuid for g in groups if g.config_uuid])
        data = [
            _group(g, live.get(g.config_uuid) if g.config_uuid else None, shown) for g in groups
        ]
        return {"data": data, "total": len(data)}

    async def history(
        self,
        search: Search = "",
        days: Annotated[int, Query(ge=1, le=180)] = 7,
        limit: Limit = 20,
        offset: Offset = 0,
    ) -> PastAlertsOut:
        m = self._m
        rows, total = await m.alerts.history(
            search=search.strip(),
            since=m.clock() - timedelta(days=days),
            offset=offset,
            limit=limit,
        )
        shown = await self._shown(rows)
        data: list[PastAlert] = [
            {
                **shown[a.alert_uuid],
                "kind": AlertKind(a.kind),
                "title": a.name,
                "config_uuid": a.config_uuid,
            }
            for a in rows
        ]
        return {"data": data, "total": total}

    async def silence(self, body: SilenceIn, who: Operator) -> None:
        await self._m.alerts.silence(
            body.alert_uuids, hours=body.hours, reason=body.reason, who=who
        )

    async def unsilence(self, body: UnsilenceIn) -> None:
        await self._m.alerts.unsilence(body.alert_uuids)

    async def messages(
        self,
        search: Search = "",
        status: Annotated[list[MessageStatus], Query(max_length=4)] = [],  # noqa: B006
        limit: Limit = 20,
        offset: Offset = 0,
    ) -> MessagesOut:
        rows, total = await self._m.notify.messages(
            search=search.strip(), status=status, offset=offset, limit=limit
        )
        return {"data": [_message(r) for r in rows], "total": total}

    async def retry(self, message_uuid: UUID) -> None:
        if not await self._m.notify.retry(message_uuid):
            raise NotFound("NOT_FOUND", "没有这条通知，或者它不是「发送失败」")

    async def _shown(self, alerts: list[Alert]) -> dict[UUID, AlertObject]:
        m = self._m
        told = await m.notify.told([a.alert_uuid for a in alerts])
        channels = {c.channel_uuid: c.name for c in await m.channels.all()}
        live = await m.configs.live({a.config_uuid for a in alerts if a.config_uuid})
        now = m.clock()
        return {
            a.alert_uuid: _object(
                a,
                live.get(a.config_uuid) if a.config_uuid else None,
                [_told(d, channels) for d in told.get(a.alert_uuid, [])],
                now,
            )
            for a in alerts
        }


# ───────────────────────────── 拼响应

#: 基础告警里这几个标签不用给人看：名字和级别另外显示，cause 只给 Alertmanager 压住重复的，
#: 其余是采集时加的
_PLUMBING = frozenset({"alertname", "severity", "cause", "job", "origin", "prometheus"})


def _object(
    alert: Alert, definition: Definition | None, told: list[ToldOut], now: datetime
) -> AlertObject:
    values, rule = [], ""
    if definition is not None:
        name = object_name(definition, alert.labels)
        found = definition.rule(alert.rule_id or "")
        rule = found.name if found else ""
        values = [
            f"{v.title} {amount(number, v.unit)}"
            for v in definition.values
            if (number := alert.values.get(v.column)) is not None
        ]
    else:
        # 同一个名字可能占两个标签（service 就是 container），只写一次
        shown = dict.fromkeys(v for k, v in sorted(alert.labels.items()) if k not in _PLUMBING)
        name = " / ".join(shown) or "—"
    silence: SilenceOut | None = None
    if alert.silenced_until is not None and alert.silenced(now):
        silence = {
            "until": iso(alert.silenced_until),
            "by": alert.silenced_by or "",
            "reason": alert.silence_reason or "",
        }
    return {
        "alert_uuid": alert.alert_uuid,
        "name": name,
        "rule": rule,
        "values": values,
        "started_at": iso(alert.started_at),
        "ended_at": iso(alert.ended_at) if alert.ended_at else None,
        "silence": silence,
        "told": told,
    }


def _group(
    group: AlertGroup, definition: Definition | None, shown: dict[UUID, AlertObject]
) -> AlertGroupOut:
    first = group.alerts[0]
    base = group.kind is AlertKind.BASE
    return {
        "kind": group.kind,
        "name": group.name,
        "config_uuid": group.config_uuid,
        "summary": first.summary,
        "level": first.labels.get("severity", "") if base else "",
        "service": first.labels.get("service", ""),
        "conditions": _conditions(definition) if definition else [],
        "started_at": iso(min(a.started_at for a in group.alerts)),
        "objects": [shown[a.alert_uuid] for a in group.alerts],
    }


def _told(told: Told, channels: dict[UUID, str]) -> ToldOut:
    row = told.delivery
    return {
        "channel": channels.get(row.channel_uuid, "已删除的渠道"),
        "level": Level(row.level),
        "at": iso(row.last_at),
        "status": told.status,
    }


def _message(row: Outgoing) -> MessageOut:
    return {
        "message_uuid": row.message_uuid,
        "title": row.title,
        "body": row.body,
        "channel": row.channel_name,
        "level": Level(row.level),
        "recovery": row.recovery,
        "objects": row.objects,
        "status": MessageStatus(row.status),
        "attempts": row.attempts,
        "error": row.error,
        "created_at": iso(row.created_at),
        "sent_at": iso(row.sent_at) if row.sent_at else None,
    }
