from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_engine.contracts import Outcome, ToolEffect
from atlas_engine.contracts.tool_names import NOTIFY_ME
from atlas_engine.contracts.tools import OnBreak, ToolResult, ToolSpec
from pydantic import BaseModel, Field, ValidationError

from .notices import Collected, TaskNotices

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

__all__ = ["PLATFORM_TOOL_TIMEOUT_S", "NotifyMeInput", "notify_me_tool", "wrong_arguments"]

PLATFORM_TOOL_TIMEOUT_S = 60

_KEY_MAX = 200

DESCRIPTION = (
    "给用户发一条通知（指令里说的「通知我」就是它）。"
    "这次是定时任务自动运行，用户没在看这段对话：要让用户知道的事，只有用它才送得到。\n\n"
    "- 指令要求通知，或者有用户需要知道的结果时才用；没有新情况就不发，直接结束\n"
    "- 一件事一条。同一次运行里的几条会合成一次推送，不用自己合并\n"
    "- key 是这件事的标识：同一个任务里，同一个标识只提醒一次，以后的运行再碰到也不会重复发。"
    "用这件事本身不变的内容组成（例如「张三 + 最后一条消息的时间」「页面 + 变化后的价格」），"
    "不要放现在的时间、第几次运行\n"
    "- 要用户回答了才能往下做的，用 ask_user_question；要用户登录、过验证码的，"
    "用 request_takeover。这两样会自动通知用户，不用再发一条"
)

_TEXT: dict[Collected, str] = {
    "kept": "已记下，这次运行结束时发给用户；中途停下来等用户时会先发。",
    "told": "这个标识以前提醒过，没有重复发。",
    "trial": "这是试运行：通知只显示在这段对话里，没有真的发出去。正式运行时会发。",
    "full": "这次运行的通知已经满了，这条没有发。剩下的合并写进最后的回答。",
    "closed": "这次定时运行已经结束或被取消，没有发出去。",
}


class NotifyMeInput(BaseModel):
    title: str = Field(
        min_length=1,
        max_length=200,
        description="一句话说清是什么事，例如「张三 · 示例公司 · 招聘」",
    )
    body: str = Field(
        default="",
        max_length=8000,
        description="正文，可以用 Markdown。写全：用户多半在手机上看，点开之前就要能看懂",
    )
    key: str | None = Field(
        default=None, max_length=_KEY_MAX, description="这件事的标识；不填就用标题"
    )


def wrong_arguments(exc: ValidationError) -> ToolResult:
    parts = [
        f"{'.'.join(str(x) for x in e.get('loc', ()))}：{e.get('msg')}" for e in exc.errors()[:3]
    ]
    return ToolResult(f"参数不对，改好再调用：{'；'.join(parts)}", outcome=Outcome.NOT_RUN)


def notify_me_tool(sessions: async_sessionmaker[AsyncSession], thread: UUID) -> ToolSpec:
    async def call(**arguments: Any) -> ToolResult:
        try:
            asked = NotifyMeInput.model_validate(arguments)
        except ValidationError as exc:
            return wrong_arguments(exc)
        title = asked.title.strip()
        key = ((asked.key or "").strip() or title)[:_KEY_MAX]
        async with sessions() as session:
            state = await TaskNotices(session).collect(
                thread, title=title, body=asked.body.strip(), key=key
            )
            await session.commit()
        notice = {"title": title, "body": asked.body.strip(), "key": key, "state": state}
        outcome = Outcome.FAILED if state == "closed" else Outcome.DONE
        return ToolResult(_TEXT[state], {"notice": notice}, outcome)

    return ToolSpec(
        name=NOTIFY_ME,
        description=DESCRIPTION,
        parameters=NotifyMeInput,
        call=call,
        effect=ToolEffect.PLAN,
        on_break=OnBreak.RERUN,
        timeout_s=PLATFORM_TOOL_TIMEOUT_S,
    )
