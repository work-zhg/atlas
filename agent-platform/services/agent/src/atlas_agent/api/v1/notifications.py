from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, status

from ...auth.authz import PrincipalDep
from ...db.models import NotificationKind
from ...deps import SessionDep, SettingsDep
from ...notifications import Inbox, NotificationSettings, Preferences
from ...schedules.repository import ScheduledTaskRepository
from ...schemas.notification import (
    NotificationPageOut,
    NotificationSettingsIn,
    NotificationSettingsOut,
    NotificationsReadIn,
    UnreadOut,
    posted_out,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationPageOut)
async def list_notifications(
    session: SessionDep,
    principal: PrincipalDep,
    kind: Annotated[NotificationKind | None, Query()] = None,
    unread: Annotated[bool, Query(description="只看未读的")] = False,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> NotificationPageOut:
    """我的通知，新的在前。"""
    found = await Inbox(session, principal.uid).page(kind=kind, unread=unread, page=page, size=size)
    return NotificationPageOut(data=[posted_out(p) for p in found.posted], total=found.total)


@router.get("/unread", response_model=UnreadOut)
async def count_unread(session: SessionDep, principal: PrincipalDep) -> UnreadOut:
    return UnreadOut(
        unread=await Inbox(session, principal.uid).unread(),
        tasks_waiting=await ScheduledTaskRepository(session).waiting_count(principal.uid),
    )


@router.post("/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_read(
    body: NotificationsReadIn, session: SessionDep, principal: PrincipalDep
) -> None:
    await Inbox(session, principal.uid).read(body.ids)


@router.get("/settings", response_model=NotificationSettingsOut)
async def get_notification_settings(
    session: SessionDep, settings: SettingsDep, principal: PrincipalDep
) -> NotificationSettingsOut:
    """我怎么收通知。waiting、ended 是手动对话的提醒：等我处理的、做完了或没做成。"""
    p = await NotificationSettings(session).of(principal.uid)
    return NotificationSettingsOut(
        waiting=p.waiting,
        ended=p.ended,
        default_channels=None if p.default_channels is None else list(p.default_channels),
        quiet_hours=p.quiet,
        enabled=bool(settings.message_url),
    )


@router.put("/settings", response_model=NotificationSettingsOut)
async def put_notification_settings(
    body: NotificationSettingsIn,
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
) -> NotificationSettingsOut:
    channels = body.default_channels
    wanted = Preferences(
        waiting=body.waiting,
        ended=body.ended,
        default_channels=None if channels is None else tuple(dict.fromkeys(channels)),
        quiet=body.quiet_hours,
    )
    await NotificationSettings(session).save(principal.uid, wanted)
    return NotificationSettingsOut(**body.model_dump(), enabled=bool(settings.message_url))
