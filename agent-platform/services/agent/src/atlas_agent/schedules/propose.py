from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from atlas_base import localize, said, utcnow, uuid7
from atlas_engine.contracts import Outcome, ToolEffect
from atlas_engine.contracts.tool_names import PROPOSE_TASK
from atlas_engine.contracts.tools import OnBreak, ToolResult, ToolSpec
from pydantic import BaseModel, Field, ValidationError

from ..settings import Settings
from .notify_me import PLATFORM_TOOL_TIMEOUT_S, wrong_arguments
from .rules import TaskLimits
from .timing import EVERY_DAY, InvalidTaskTime, TaskTime, Weekday

__all__ = ["ProposeTaskInput", "propose_task_tool"]

_SHOWN = 3

DESCRIPTION = (
    "给用户拟一个定时任务：以后到点自动新开一段对话、按写好的指令运行。"
    "用户说「以后每天 9 点帮我…」「每 15 分钟看一次」「明天下午提醒我…」这类话时用。\n\n"
    "- 它只产出一张草稿卡片，用户点「创建」才会真的建；你建不了，也不要说已经建好了\n"
    "- 到点运行时看不到现在这段对话，所以 instructions 要写全："
    "打开哪里、看什么、怎么判断、结果怎么处理\n"
    "- 要让用户知道的，在 instructions 里写「用「通知我」告诉我…」，"
    "并写明标识用什么（同一个标识只提醒一次），没有新情况就不通知\n"
    "- 用户没说的（时段、星期），按常理补上，写进 assumed 让用户看见\n"
    "- 用户要改，就按改好的内容再调用一次"
)


class ProposeTaskInput(BaseModel):
    name: str = Field(min_length=1, max_length=128, description="任务名，短，例如「每日简报」")
    instructions: str = Field(
        min_length=1, max_length=20_000, description="每次运行时发给智能体的完整指令"
    )
    repeat: Literal["every_minutes", "daily", "weekly", "monthly", "once", "cron"]
    minutes: int | None = Field(default=None, description="every_minutes：每隔几分钟")
    start: str | None = Field(default=None, description="every_minutes：时段开头，HH:MM")
    end: str | None = Field(default=None, description="every_minutes：时段结尾，HH:MM")
    weekdays: list[Weekday] | None = Field(
        default=None, description="1 = 周一 … 7 = 周日；weekly 必填，工作日是 [1,2,3,4,5]"
    )
    at: list[str] | None = Field(
        default=None, description="daily、weekly、monthly、once：几点几分，HH:MM；once 只填一个"
    )
    day: int | None = Field(default=None, description="monthly：几号，1–28")
    date: str | None = Field(default=None, description="once：哪一天，YYYY-MM-DD")
    cron: str | None = Field(default=None, description="cron：五段表达式，分 时 日 月 星期")
    notify_every_run: bool = Field(
        default=False, description="不管有没有事，每次跑完都给用户发摘要；日报这类任务才开"
    )
    assumed: list[str] = Field(
        default_factory=list,
        max_length=5,
        description="用户没说、你替他补上的，一条一句，例如「你没说时段，先按 09:00–21:00」",
    )

    def rule(self) -> dict[str, Any]:
        match self.repeat:
            case "every_minutes":
                window = {"start": self.start, "end": self.end, "weekdays": self.weekdays}
                given = {k: v for k, v in window.items() if v is not None}
                return {"kind": "interval", "minutes": self.minutes, **given}
            case "daily":
                days = self.weekdays or list(EVERY_DAY)
                return {"kind": "calendar", "at": self.at, "weekdays": days}
            case "weekly":
                return {"kind": "calendar", "at": self.at, "weekdays": self.weekdays}
            case "monthly":
                return {"kind": "calendar", "at": self.at, "day_of_month": self.day}
            case "once":
                return {"kind": "once", "at": f"{self.date}T{next(iter(self.at or []), '')}"}
            case "cron":
                return {"kind": "cron", "expression": self.cron}


def propose_task_tool(
    settings: Settings, *, agent: UUID, device: UUID | None, timezone: str, locale: str
) -> ToolSpec:
    async def call(**arguments: Any) -> ToolResult:
        try:
            asked = ProposeTaskInput.model_validate(arguments)
            time = TaskTime.model_validate({"rule": asked.rule(), "timezone": timezone})
            time.check(TaskLimits.of(settings).min_interval)
        except ValidationError as exc:
            return wrong_arguments(exc)
        except InvalidTaskTime as exc:
            return ToolResult(
                f"这个时间用不了：{localize(said(exc), locale)}", outcome=Outcome.NOT_RUN
            )
        upcoming = time.upcoming(utcnow(), _SHOWN)
        if not upcoming:
            return ToolResult(
                "这个时间已经过了，不会再运行。换一个以后的时间。", outcome=Outcome.NOT_RUN
            )
        draft = {
            "id": str(uuid7()),
            "agent_id": str(agent),
            "device_id": str(device) if device is not None else None,
            "name": asked.name.strip(),
            "instructions": asked.instructions.strip(),
            "time": time.rule.model_dump(mode="json"),
            "timezone": timezone,
            "every_run": asked.notify_every_run,
            "assumed": asked.assumed,
            "next": [at.isoformat() for at in upcoming],
        }
        return ToolResult(
            "草稿已经显示给用户，用户点「创建」以后才会生效。简单说一句你拟了什么，不要重复卡片里的内容。",
            artifact={"task_draft": draft},
        )

    return ToolSpec(
        name=PROPOSE_TASK,
        description=DESCRIPTION,
        parameters=ProposeTaskInput,
        call=call,
        effect=ToolEffect.PLAN,
        on_break=OnBreak.RERUN,
        timeout_s=PLATFORM_TOOL_TIMEOUT_S,
    )
