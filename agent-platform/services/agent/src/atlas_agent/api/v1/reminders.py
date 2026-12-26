from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from ...deps import CurrentUserDep, SessionDep, SettingsDep
from ...reminders import Preferences, ReminderPreferences

router = APIRouter(prefix="/reminders", tags=["reminders"])


class ReminderSettingsIn(BaseModel):
    waiting: bool
    ended: bool


class ReminderSettingsOut(ReminderSettingsIn):
    enabled: bool


@router.get("/settings", response_model=ReminderSettingsOut)
async def get_reminder_settings(
    session: SessionDep, settings: SettingsDep, uid: CurrentUserDep
) -> ReminderSettingsOut:
    """我收哪几类提醒：waiting = 等我处理的，ended = 做完了或没做成。enabled = 接入了消息服务。"""
    p = await ReminderPreferences(session).of(uid)
    return ReminderSettingsOut(waiting=p.waiting, ended=p.ended, enabled=bool(settings.message_url))


@router.put("/settings", response_model=ReminderSettingsOut)
async def put_reminder_settings(
    body: ReminderSettingsIn, session: SessionDep, settings: SettingsDep, uid: CurrentUserDep
) -> ReminderSettingsOut:
    await ReminderPreferences(session).save(uid, Preferences(body.waiting, body.ended))
    await session.commit()
    return ReminderSettingsOut(
        waiting=body.waiting, ended=body.ended, enabled=bool(settings.message_url)
    )
