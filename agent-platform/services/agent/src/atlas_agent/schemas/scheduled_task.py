from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from atlas_base import clipped, known_timezone
from atlas_engine.contracts import ApprovalMode
from atlas_servicekit import Said
from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from ..db.models import FireReason, FireStatus, FireTrigger, PauseReason, Run
from ..schedules.repository import FireRow, TaskRow
from ..schedules.rules import NoticeRules
from ..schedules.templates import TaskTemplate
from ..schedules.timing import AnyRule, TaskTime
from .agent import AgentStatus

_SAID = 300

type TaskFilter = Literal["enabled", "paused", "attention"]
type FireFilter = Literal["notified", "attention"]
type Timezone = Annotated[str, AfterValidator(known_timezone)]
type TaskName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]
type Instructions = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)
]


class ScheduledTaskIn(BaseModel):
    name: TaskName
    agent_id: UUID
    device_id: UUID | None = Field(
        default=None, description="本机 CLI 智能体在哪台电脑上跑；空 = 默认的那台"
    )
    instructions: Instructions
    model: str | None = Field(default=None, max_length=128, description="空 = 跟智能体走")
    approval_mode: ApprovalMode | None = Field(default=None, description="空 = 跟智能体走")
    time: AnyRule
    timezone: Timezone | None = Field(default=None, description="空 = 本人的时区")
    notice: NoticeRules = Field(default_factory=NoticeRules)


class ScheduledTaskCreate(ScheduledTaskIn):
    id: UUID | None = Field(
        default=None, description="对话里的草稿自带编号：同一份草稿只会建出一个任务"
    )
    enabled: bool = True


class TaskTrialIn(ScheduledTaskIn):
    """按还没保存的设置跑一次。通知只显示在对话里，不发出去。"""

    task_id: UUID | None = Field(
        default=None, description="正在编辑的任务：用它的工作目录；新建时空着"
    )


class TaskTimeIn(BaseModel):
    time: AnyRule
    timezone: Timezone | None = None


class TaskTimesOut(BaseModel):
    """接下来几次。wrong 不为空 = 这个时间用不了，说明为什么。"""

    next: list[datetime]
    timezone: str
    wrong: Said | None = None


class TaskAgentOut(BaseModel):
    id: UUID
    name: str
    avatar_key: str
    status: AgentStatus


class TaskDeviceOut(BaseModel):
    id: UUID
    name: str
    revoked: bool


class TaskFireOut(BaseModel):
    """触发记录：到点一次一条。"""

    id: UUID
    trigger: FireTrigger
    due_at: datetime
    merged: int = Field(description="停机错过、合进这一次的有几次")
    status: FireStatus
    reason: FireReason | None
    thread_id: UUID | None
    run_id: UUID | None
    notified: int
    finished_at: datetime | None
    seconds: int | None = Field(default=None, description="跑了多久")
    tokens: int | None = None
    said: Said | None = Field(default=None, description="最后一段回答的开头，或没跑成的原因")


class ScheduledTaskOut(BaseModel):
    id: UUID
    name: str
    agent: TaskAgentOut
    device: TaskDeviceOut | None
    workspace_dir: str
    instructions: str
    model: str | None
    approval_mode: ApprovalMode | None
    time: AnyRule
    timezone: str
    notice: NoticeRules
    enabled: bool
    paused_because: PauseReason | None
    next_at: datetime | None
    last: TaskFireOut | None = Field(description="没完的那次；都完了就是最近一次")
    created_at: datetime


class ScheduledTaskPageOut(BaseModel):
    data: list[ScheduledTaskOut]
    total: int


class TaskFirePageOut(BaseModel):
    data: list[TaskFireOut]
    total: int


class TaskTemplateOut(BaseModel):
    id: str
    group: str
    name: str
    description: str
    task_name: str
    instructions: str
    time: AnyRule
    notice: NoticeRules
    acts_for_me: bool = Field(description="会以本人的名义往外发消息，新建时要提醒")


def fire_out(row: FireRow) -> TaskFireOut:
    f, run = row.fire, row.run
    return TaskFireOut(
        id=f.fire_uuid,
        trigger=f.trigger,
        due_at=f.due_at,
        merged=f.merged,
        status=f.status,
        reason=f.reason,
        thread_id=f.thread_uuid,
        run_id=f.run_uuid,
        notified=f.notified,
        finished_at=f.finished_at,
        seconds=_seconds(run),
        tokens=run.total_tokens if run is not None else None,
        said=_said(row),
    )


def _seconds(run: Run | None) -> int | None:
    if run is None or run.started_at is None or run.finished_at is None:
        return None
    return int((run.finished_at - run.started_at).total_seconds())


def _said(row: FireRow) -> str | None:
    if row.fire.status == "failed" and row.run is not None:
        return row.run.problem
    return clipped(row.said, _SAID) or None


def task_out(row: TaskRow) -> ScheduledTaskOut:
    task, agent, device = row.task, row.agent, row.device
    time = TaskTime.model_validate({"rule": task.time_rule, "timezone": task.timezone})
    return ScheduledTaskOut(
        id=task.task_uuid,
        name=task.name,
        agent=TaskAgentOut(
            id=agent.agent_uuid,
            name=agent.name,
            avatar_key=agent.avatar_key,
            status=agent.status,  # type: ignore[arg-type]
        ),
        device=None
        if device is None
        else TaskDeviceOut(
            id=device.device_uuid, name=device.name, revoked=device.status != "active"
        ),
        workspace_dir=task.workspace_dir,
        instructions=task.instructions,
        model=task.model,
        approval_mode=task.approval_mode,
        time=time.rule,
        timezone=time.timezone,
        notice=NoticeRules.model_validate(task.notice),
        enabled=task.enabled,
        paused_because=task.paused_because,
        next_at=task.next_at,
        last=fire_out(row.last) if row.last is not None else None,
        created_at=task.created_at,
    )


def template_out(template: TaskTemplate, locale: str) -> TaskTemplateOut:
    return TaskTemplateOut(
        id=template.id,
        time=template.time,
        notice=template.notice,
        acts_for_me=template.acts_for_me,
        **template.said(locale).model_dump(),
    )
