from __future__ import annotations

from typing import Annotated
from uuid import UUID

from atlas_base import current_locale
from fastapi import APIRouter, Depends, Query, Request, status

from ...auth.authz import PrincipalDep
from ...deps import ExecutorDep, RunServiceDep, SessionDep, SettingsDep
from ...schedules.conversation import TaskConversations
from ...schedules.tasks import ScheduledTasks
from ...schedules.templates import task_templates
from ...schedules.trials import TaskTrials
from ...schemas.notification import NotificationPageOut, posted_out
from ...schemas.scheduled_task import (
    FireFilter,
    ScheduledTaskCreate,
    ScheduledTaskIn,
    ScheduledTaskOut,
    ScheduledTaskPageOut,
    TaskFilter,
    TaskFireOut,
    TaskFirePageOut,
    TaskTemplateOut,
    TaskTimeIn,
    TaskTimesOut,
    TaskTrialIn,
    fire_out,
    task_out,
    template_out,
)

router = APIRouter(prefix="/scheduled-tasks", tags=["scheduled-tasks"])

Page = Annotated[int, Query(ge=1)]
Size = Annotated[int, Query(ge=1, le=100)]


async def _tasks(
    request: Request, session: SessionDep, settings: SettingsDep, principal: PrincipalDep
) -> ScheduledTasks:
    return ScheduledTasks(session, settings, principal, request.app.state.uc)


async def _trials(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    executor: ExecutorDep,
    principal: PrincipalDep,
) -> TaskTrials:
    state = request.app.state
    conversations = TaskConversations(settings, state.uc, executor, getattr(state, "memory", None))
    return TaskTrials(session, conversations, principal)


TasksDep = Annotated[ScheduledTasks, Depends(_tasks)]
TrialsDep = Annotated[TaskTrials, Depends(_trials)]


@router.get("", response_model=ScheduledTaskPageOut)
async def list_scheduled_tasks(
    tasks: TasksDep,
    state: Annotated[TaskFilter | None, Query()] = None,
    q: Annotated[str, Query(max_length=128, description="按名称找")] = "",
    page: Page = 1,
    size: Size = 20,
) -> ScheduledTaskPageOut:
    """我的定时任务，新的在前。attention = 等我处理、最近一次没跑成、被系统暂停了的。"""
    rows, total = await tasks.page(state=state, q=q, page=page, size=size)
    return ScheduledTaskPageOut(data=[task_out(r) for r in rows], total=total)


@router.post("", response_model=ScheduledTaskOut, status_code=status.HTTP_201_CREATED)
async def create_scheduled_task(body: ScheduledTaskCreate, tasks: TasksDep) -> ScheduledTaskOut:
    """带着 id 再建一次，返回已经建好的那个。"""
    return task_out(await tasks.create(body))


@router.get("/templates", response_model=list[TaskTemplateOut])
async def list_task_templates() -> list[TaskTemplateOut]:
    """新建时可以选的模板，文字按界面语言给。存下来就是普通任务，以后和模板无关。"""
    locale = current_locale()
    return [template_out(template, locale) for template in task_templates()]


@router.post("/preview", response_model=TaskTimesOut)
async def preview_task_times(body: TaskTimeIn, tasks: TasksDep) -> TaskTimesOut:
    """接下来 5 次是什么时候；和真正触发用同一段计算。"""
    return tasks.upcoming(body)


@router.post("/try", response_model=TaskFireOut)
async def try_task(body: TaskTrialIn, trials: TrialsDep) -> TaskFireOut:
    """现在就跑一次，thread_id 是那段对话。真的会操作网页和文件，只是通知不发出去。"""
    return fire_out(await trials.start(body))


@router.get("/{task_id}", response_model=ScheduledTaskOut)
async def get_scheduled_task(task_id: UUID, tasks: TasksDep) -> ScheduledTaskOut:
    return task_out(await tasks.get(task_id))


@router.put("/{task_id}", response_model=ScheduledTaskOut)
async def update_scheduled_task(
    task_id: UUID, body: ScheduledTaskIn, tasks: TasksDep
) -> ScheduledTaskOut:
    """改名以后工作目录不变。"""
    return task_out(await tasks.update(task_id, body))


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_scheduled_task(task_id: UUID, tasks: TasksDep, runs: RunServiceDep) -> None:
    """没跑完的那次一起取消；跑过的对话、通知和工作目录里的文件都留着。"""
    await tasks.delete(task_id, runs)


@router.post("/{task_id}/enable", response_model=ScheduledTaskOut)
async def enable_scheduled_task(task_id: UUID, tasks: TasksDep) -> ScheduledTaskOut:
    return task_out(await tasks.enable(task_id))


@router.post("/{task_id}/pause", response_model=ScheduledTaskOut)
async def pause_scheduled_task(task_id: UUID, tasks: TasksDep) -> ScheduledTaskOut:
    """以后不再到点运行；正在跑的那次接着跑完。"""
    return task_out(await tasks.pause(task_id))


@router.post(
    "/{task_id}/copy", response_model=ScheduledTaskOut, status_code=status.HTTP_201_CREATED
)
async def copy_scheduled_task(task_id: UUID, tasks: TasksDep) -> ScheduledTaskOut:
    """复制出来的是停用的，有自己的工作目录。"""
    return task_out(await tasks.copy(task_id))


@router.post("/{task_id}/run", response_model=TaskFireOut)
async def run_scheduled_task(task_id: UUID, tasks: TasksDep) -> TaskFireOut:
    """现在就跑一次，不影响原来的到点时间；上一次还没结束就报 TASK_STILL_RUNNING。"""
    return fire_out(await tasks.run_now(task_id))


@router.get("/{task_id}/fires", response_model=TaskFirePageOut)
async def list_task_fires(
    task_id: UUID,
    tasks: TasksDep,
    show: Annotated[FireFilter | None, Query()] = None,
    page: Page = 1,
    size: Size = 20,
) -> TaskFirePageOut:
    """运行记录，新的在前。notified = 发过通知的；attention = 等我处理、跳过、没跑成的。"""
    rows, total = await tasks.fires(task_id, show=show, page=page, size=size)
    return TaskFirePageOut(data=[fire_out(r) for r in rows], total=total)


@router.get("/{task_id}/notifications", response_model=NotificationPageOut)
async def list_task_notifications(
    task_id: UUID, tasks: TasksDep, page: Page = 1, size: Size = 20
) -> NotificationPageOut:
    found = await tasks.notifications(task_id, page=page, size=size)
    return NotificationPageOut(data=[posted_out(p) for p in found.posted], total=found.total)
