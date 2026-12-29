from __future__ import annotations

from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter, Query, Response

from ..console import Direction, Filter, Record, RecordDetail, RecordStatus
from ..i18n import t
from ..outbound import SendStatus
from .deps import ManagerDep, MessageDep, SessionDep

router = APIRouter(prefix="/v1/records", tags=["消息记录"])

STATUSES: dict[RecordStatus, tuple[Direction, str]] = {
    RecordStatus.SENT: (Direction.OUT, t("status.sent")),
    RecordStatus.SENDING: (Direction.OUT, t("status.sending")),
    RecordStatus.PARTIAL: (Direction.OUT, t("status.partial")),
    RecordStatus.UNMATCHED: (Direction.OUT, t("status.unmatched")),
    RecordStatus.UNKNOWN: (Direction.OUT, t("status.unknown")),
    RecordStatus.FAILED: (Direction.OUT, t("status.failed")),
    RecordStatus.HANDED: (Direction.IN, t("status.handed")),
    RecordStatus.HANDLING: (Direction.IN, t("status.handling")),
    RecordStatus.STUCK: (Direction.IN, t("status.stuck")),
    RecordStatus.HELD: (Direction.IN, t("status.held")),
    RecordStatus.EXPIRED: (Direction.IN, t("status.expired")),
    RecordStatus.IGNORED: (Direction.IN, t("status.ignored")),
}


class RecordOut(TypedDict):
    id: str
    direction: Direction
    at: str
    title: str
    who: str
    people: int
    bot_id: str
    bot_name: str | None
    channel_name: str | None
    system_name: str | None
    status: RecordStatus
    status_name: str


class RecordPageOut(TypedDict):
    items: list[RecordOut]
    next: str | None


class StatusOut(TypedDict):
    code: RecordStatus
    name: str
    direction: Direction


class StepOut(TypedDict):
    text: str
    ok: bool
    at: str | None
    note: str | None


class PersonLineOut(TypedDict):
    name: str
    status: SendStatus
    reason: str | None


class RecordDetailOut(RecordOut):
    steps: list[StepOut]
    recipients: list[PersonLineOut]
    private: bool
    text: str | None
    can_resend: bool


def _view(r: Record) -> RecordOut:
    return {
        "id": str(r.record_uuid),
        "direction": r.direction,
        "at": iso(r.at),
        "title": r.title,
        "who": r.who,
        "people": r.people,
        "bot_id": str(r.bot_uuid),
        "bot_name": r.bot_name,
        "channel_name": r.channel_name,
        "system_name": r.system_name,
        "status": r.status,
        "status_name": STATUSES[r.status][1],
    }


def _detail(d: RecordDetail) -> RecordDetailOut:
    return {
        **_view(d.record),
        "steps": [
            {"text": s.text, "ok": s.ok, "at": iso(s.at) if s.at else None, "note": s.note}
            for s in d.steps
        ],
        "recipients": [{"name": p.name, "status": p.status, "reason": p.reason} for p in d.people],
        "private": d.record.private,
        "text": d.text,
        "can_resend": d.can_resend,
    }


@router.get("")
async def records(
    _: ManagerDep,
    ms: MessageDep,
    session: SessionDep,
    direction: Direction | None = None,
    status: RecordStatus | None = None,
    system: str | None = None,
    channel: str | None = None,
    bot: UUID | None = None,
    q: Annotated[str, Query(max_length=50)] = "",
    cursor: str | None = None,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> RecordPageOut:
    items, after = await ms.records(session).page(
        Filter(direction, status, system, channel, bot, q), cursor=cursor, size=size
    )
    return {"items": [_view(r) for r in items], "next": after}


@router.get("/statuses")
async def statuses(_: ManagerDep) -> list[StatusOut]:
    return [{"code": s, "name": n, "direction": d} for s, (d, n) in STATUSES.items()]


@router.get("/{direction}/{record_uuid}")
async def record(
    direction: Direction, record_uuid: UUID, _: ManagerDep, ms: MessageDep, session: SessionDep
) -> RecordDetailOut:
    return _detail(await ms.records(session).detail(direction, record_uuid))


@router.post("/out/{record_uuid}/resend", status_code=204)
async def resend(record_uuid: UUID, _: ManagerDep, ms: MessageDep, session: SessionDep) -> Response:
    """重新发送没送达的部分：已经收到的人不会再收到。结果未知的会再发一次。"""
    await ms.records(session).detail(Direction.OUT, record_uuid)
    await ms.outbound(session).resend(record_uuid)
    return Response(status_code=204)


@router.post("/out/{record_uuid}/settle", status_code=204)
async def settle(record_uuid: UUID, _: ManagerDep, ms: MessageDep, session: SessionDep) -> Response:
    """结果未知的标记为已送达。"""
    await ms.outbound(session).settle_unknown(record_uuid)
    return Response(status_code=204)
