from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field, StringConstraints

from ..alerts import Alert, AlertKind
from ..configs import Definition, Level
from ..configs.message import object_name
from ..errors import NotFound
from ..i18n import t
from ..notify import MessageStatus, Outgoing, Told, channel_title
from ..rules.text import amount
from ..wiring import Monitoring
from .configs import condition_of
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
    message_uuid: UUID | None
    channel: str
    level: Level
    at: str
    status: MessageStatus
    error: str | None


class AlertOut(TypedDict):
    alert_uuid: UUID
    kind: AlertKind
    name: str
    object: str
    config_uuid: UUID | None
    rule: str
    condition: str
    summary: str
    service: str
    values: list[str]
    started_at: str
    ended_at: str | None
    silence: SilenceOut | None
    told: list[ToldOut]


class AlertsOut(TypedDict):
    data: list[AlertOut]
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
        """未恢复的不分页：每个对象至少占一条时间序列，总数有上限。"""
        rows = await self._m.alerts.current()
        return {"data": await self._shown(rows), "total": len(rows)}

    async def history(
        self,
        search: Search = "",
        days: Annotated[int, Query(ge=1, le=180)] = 7,
        limit: Limit = 20,
        offset: Offset = 0,
    ) -> AlertsOut:
        m = self._m
        rows, total = await m.alerts.history(
            search=search.strip(),
            since=m.clock() - timedelta(days=days),
            offset=offset,
            limit=limit,
        )
        return {"data": await self._shown(rows), "total": total}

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
            raise NotFound("NOT_FOUND", t("message.notRetryable"))

    async def _shown(self, alerts: list[Alert]) -> list[AlertOut]:
        m = self._m
        told = await m.notify.told([a.alert_uuid for a in alerts])
        channels = {c.channel_uuid: c.name for c in await m.channels.all()}
        live = await m.configs.live({a.config_uuid for a in alerts if a.config_uuid})
        now = m.clock()
        return [
            _alert(
                a,
                live.get(a.config_uuid) if a.config_uuid else None,
                [_told(d, channels) for d in told.get(a.alert_uuid, [])],
                now,
            )
            for a in alerts
        ]


_PLUMBING = frozenset({"alertname", "severity", "cause", "job", "origin", "prometheus"})


def _alert(
    alert: Alert, definition: Definition | None, told: list[ToldOut], now: datetime
) -> AlertOut:
    values, rule, condition = [], "", ""
    if definition is not None:
        name = object_name(definition, alert.labels)
        found = definition.rule(alert.rule_id or "")
        if found:
            rule, condition = found.name, condition_of(definition, found)
        values = [
            f"{v.title} {amount(number, v.unit)}"
            for v in definition.values
            if (number := alert.values.get(v.column)) is not None
        ]
    else:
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
        "kind": AlertKind(alert.kind),
        "name": alert.title,
        "object": name,
        "config_uuid": alert.config_uuid,
        "rule": rule,
        "condition": condition,
        "summary": alert.said,
        "service": alert.labels.get("service", ""),
        "values": values,
        "started_at": iso(alert.started_at),
        "ended_at": iso(alert.ended_at) if alert.ended_at else None,
        "silence": silence,
        "told": told,
    }


def _told(told: Told, channels: dict[UUID, str]) -> ToldOut:
    row = told.delivery
    return {
        "message_uuid": row.message_uuid,
        "channel": channels.get(row.channel_uuid, t("channel.gone")),
        "level": Level(row.level),
        "at": iso(row.last_at),
        "status": told.status,
        "error": told.error,
    }


def _message(row: Outgoing) -> MessageOut:
    return {
        "message_uuid": row.message_uuid,
        "title": row.heading,
        "body": row.words,
        "channel": channel_title(row.channel_name),
        "level": Level(row.level),
        "recovery": row.recovery,
        "objects": row.objects,
        "status": MessageStatus(row.status),
        "attempts": row.attempts,
        "error": row.problem,
        "created_at": iso(row.created_at),
        "sent_at": iso(row.sent_at) if row.sent_at else None,
    }
