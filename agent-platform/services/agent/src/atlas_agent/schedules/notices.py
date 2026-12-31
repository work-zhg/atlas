from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Literal
from uuid import UUID

from atlas_base import clipped, joined, utcnow, uuid7
from atlas_tenancy import TenantScope
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import (
    FIRE_OPEN,
    Approval,
    Device,
    Notification,
    NotificationKind,
    Run,
    ScheduledTask,
    TaskFire,
    ToldBefore,
)
from ..db.session import fetch_one
from ..i18n import t
from ..notifications import Outbox
from ..reminders import Wait
from .rules import NoticeRules

__all__ = ["Collected", "TaskNotices"]

type Collected = Literal["kept", "told", "trial", "full", "closed"]

_MOST = 50
_SUMMARY_MAX = 2000


class TaskNotices:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._outbox = Outbox(session)

    async def collect(self, thread_uuid: UUID, *, title: str, body: str, key: str) -> Collected:
        fire = await self._session.scalar(
            select(TaskFire)
            .where(TaskFire.thread_uuid == thread_uuid, TaskFire.status.in_(FIRE_OPEN))
            .with_for_update()
        )
        if fire is None:
            return "closed"
        if fire.is_trial:
            return "trial"
        task = await fetch_one(
            self._session, ScheduledTask, ScheduledTask.task_uuid == fire.task_uuid
        )
        if task is None:
            return "closed"
        note = await self._outbox.collecting(fire.fire_uuid)
        if note is not None and len(note.items) >= _MOST:
            return "full"
        if await self._told(task.task_uuid, key):
            return "told"
        if note is None:
            note = self._outbox.keep(self._new(fire, task, "result", []))
        note.add({"title": title, "body": body, "key": key})
        fire.notified += 1
        await self._session.flush()
        return "kept"

    async def _told(self, task_uuid: UUID, key: str) -> bool:
        now = utcnow()
        first = await self._session.scalar(
            insert(ToldBefore)
            .values(
                tenant_uuid=TenantScope.require(), task_uuid=task_uuid, key=key, last_seen_at=now
            )
            .on_conflict_do_nothing(constraint="uk_task_told_key")
            .returning(ToldBefore.id)
        )
        if first is not None:
            return False
        await self._session.execute(
            update(ToldBefore)
            .where(ToldBefore.task_uuid == task_uuid, ToldBefore.key == key)
            .values(last_seen_at=now)
        )
        return True

    async def waiting(
        self, fire: TaskFire, task: ScheduledTask, pending: Sequence[Approval]
    ) -> None:
        await self._send_collected(fire, task)
        ids = {a.approval_uuid for a in pending}
        note = await self._outbox.unsettled(fire.fire_uuid, "waiting")
        if note is not None and note.subject_uuid not in ids:
            covered = [a for a in pending if a.created_at <= note.created_at]
            if covered:
                note.subject_uuid = covered[0].approval_uuid
            else:
                note.settle(utcnow())
                note = None
        if note is None and pending:
            wait = Wait.of(pending[0])
            body = wait.what
            if len(pending) > 1:
                body = joined([body, t("reminder.pending", count=len(pending))])
            fresh = self._new(fire, task, "waiting", [_item(wait.state, body)])
            fresh.subject_uuid = pending[0].approval_uuid
            fire.notified += 1
            await self._outbox.send(fresh, _rules(task).channels)

    async def resumed(self, fire: TaskFire) -> None:
        note = await self._outbox.unsettled(fire.fire_uuid, "waiting")
        if note is not None:
            note.settle(utcnow())

    async def ended(self, fire: TaskFire, task: ScheduledTask, run: Run | None, said: str) -> None:
        await self.resumed(fire)
        await self._send_collected(fire, task)
        rules = _rules(task)
        match fire.status:
            case "done":
                await self._recovered(task, utcnow())
                if rules.every_run and not fire.notified and said:
                    item = _item(t("schedule.summary"), clipped(said, _SUMMARY_MAX))
                    fire.notified += 1
                    await self._outbox.send(self._new(fire, task, "result", [item]), rules.channels)
            case "failed":
                problem = run.problem if run is not None else None
                await self._failed(fire, task, problem or t("schedule.runFailed"))

    async def not_started(self, fire: TaskFire, task: ScheduledTask) -> None:
        await self._failed(fire, task, await self._why(fire, task))

    async def paused(self, fire: TaskFire, task: ScheduledTask) -> None:
        note = self._new(
            fire, task, "paused", [_item(t("schedule.pausedTitle"), await self._why(fire, task))]
        )
        fire.notified += 1
        await self._outbox.send(note, _rules(task).channels)

    async def _failed(self, fire: TaskFire, task: ScheduledTask, why: str) -> None:
        rules = _rules(task)
        if not rules.on_failed or task.failed_notice_uuid is not None:
            return
        state = t("schedule.failedTitle") if fire.run_uuid else t("schedule.notStartedTitle")
        note = self._new(fire, task, "failed", [_item(state, why)])
        fire.notified += 1
        await self._outbox.send(note, rules.channels)
        task.failed_notice_uuid = note.notification_uuid

    async def _recovered(self, task: ScheduledTask, now: datetime) -> None:
        if task.failed_notice_uuid is not None:
            await self._outbox.settle(task.failed_notice_uuid, now)
            task.failed_notice_uuid = None

    async def _send_collected(self, fire: TaskFire, task: ScheduledTask) -> None:
        note = await self._outbox.collecting(fire.fire_uuid)
        if note is not None:
            await self._outbox.send(note, _rules(task).channels)

    async def _why(self, fire: TaskFire, task: ScheduledTask) -> str:
        match fire.reason:
            case "device_offline":
                return t("schedule.deviceOffline", name=await self._device_name(task))
            case "device_gone":
                return t("schedule.deviceGone", name=await self._device_name(task))
            case "agent_gone":
                return t("schedule.agentGone")
            case "bad_settings":
                return t("schedule.badSettings")
            case _:
                return t("schedule.systemBusy")

    async def _device_name(self, task: ScheduledTask) -> str:
        if task.device_uuid is None:
            return t("device.defaultName")
        name = await self._session.scalar(
            select(Device.name).where(Device.device_uuid == task.device_uuid)
        )
        return name or t("device.defaultName")

    @staticmethod
    def _new(
        fire: TaskFire, task: ScheduledTask, kind: NotificationKind, items: list[dict[str, str]]
    ) -> Notification:
        return Notification(
            notification_uuid=uuid7(),
            user_uuid=task.user_uuid,
            agent_uuid=task.agent_uuid,
            kind=kind,
            title=task.name,
            items=items,
            source_uuid=fire.fire_uuid,
            thread_uuid=fire.thread_uuid,
            link=None if fire.thread_uuid is not None else f"/tasks/{task.task_uuid}",
        )


def _item(title: str, body: str) -> dict[str, str]:
    return {"title": title, "body": body}


def _rules(task: ScheduledTask) -> NoticeRules:
    return NoticeRules.model_validate(task.notice)
