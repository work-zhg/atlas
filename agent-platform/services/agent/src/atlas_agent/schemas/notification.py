from __future__ import annotations

from datetime import datetime
from uuid import UUID

from atlas_servicekit import Said
from pydantic import BaseModel, Field

from ..db.models import DeliveryReason, DeliveryStatus, NotificationKind
from ..notifications import Posted, QuietHours
from ..schedules.rules import Channel


class NotificationItemOut(BaseModel):
    title: Said
    body: Said
    key: str = ""


class NotificationDeliveryOut(BaseModel):
    channel: str
    status: DeliveryStatus
    reason: DeliveryReason | None
    problem: str | None


class NotificationOut(BaseModel):
    id: UUID
    kind: NotificationKind
    title: str
    items: list[NotificationItemOut]
    link: str | None = Field(description="点开去哪一页；空 = 那段对话")
    thread_id: UUID | None
    sent_at: datetime
    read: bool
    settled_at: datetime | None = Field(description="已处理、已恢复的时间")
    deliveries: list[NotificationDeliveryOut]


class NotificationPageOut(BaseModel):
    data: list[NotificationOut]
    total: int


class UnreadOut(BaseModel):
    unread: int
    tasks_waiting: int = Field(description="停下来等我处理的定时任务有几个")


class NotificationsReadIn(BaseModel):
    ids: list[UUID] | None = Field(default=None, max_length=200, description="空 = 全部标成已读")


class NotificationSettingsIn(BaseModel):
    waiting: bool
    ended: bool
    default_channels: list[Channel] | None = Field(
        default=None, max_length=8, description="新任务默认勾的渠道；空 = 没设过"
    )
    quiet_hours: QuietHours | None = None


class NotificationSettingsOut(NotificationSettingsIn):
    enabled: bool = Field(description="接入了消息服务")


def posted_out(posted: Posted) -> NotificationOut:
    n = posted.notification
    assert n.sent_at is not None
    return NotificationOut(
        id=n.notification_uuid,
        kind=n.kind,
        title=n.title,
        items=[NotificationItemOut.model_validate(i) for i in n.items],
        link=n.link,
        thread_id=n.thread_uuid,
        sent_at=n.sent_at,
        read=n.read_at is not None,
        settled_at=n.settled_at,
        deliveries=[
            NotificationDeliveryOut(
                channel=d.channel, status=d.status, reason=d.reason, problem=d.problem
            )
            for d in posted.deliveries
        ],
    )
