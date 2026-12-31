from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from atlas_engine.contracts import ApprovalMode
from atlas_engine.contracts.mcp_naming import SERVER_NAME_PATTERN
from atlas_engine.contracts.suspension import SuspensionReason
from pydantic import BaseModel, BeforeValidator, Field

from .agent import AgentStatus
from .device import ThreadDeviceOut
from .run import RunStatus

ThreadStatusIn = Literal["active", "archived"]

ThreadStatus = Literal["active", "archived", "ephemeral", "preview"]
TitleSource = Literal["pending", "generated", "fallback", "manual"]


class ThreadCreate(BaseModel):
    agent_id: UUID
    title: str = Field(default="", max_length=256)
    memory: Literal["on", "off"] | None = None
    workspace_dir: str | None = Field(default=None, max_length=1024)
    app_workspace: UUID | None = None
    platform_services: list[Annotated[str, Field(pattern=SERVER_NAME_PATTERN)]] = Field(
        default_factory=list, max_length=8
    )
    device_id: UUID | None = None
    project_dir: str | None = Field(default=None, max_length=1024)


class ThreadUpdate(BaseModel):
    """重命名会把 title_source 置为 manual —— 之后永不被自动生成覆盖（决策 5）。"""

    title: str | None = Field(default=None, max_length=256)
    status: ThreadStatusIn | None = None


class ThreadRunState(BaseModel):
    """会话最近一个 run 的状态 —— 列表上的「运行中 / 待审批 / 等待子智能体 / 失败」。"""

    id: UUID
    status: RunStatus
    waiting: list[SuspensionReason] = []
    needs_approval: bool = False


class ThreadApprovalOut(BaseModel):
    """审批模式（doc/native-approval-mode-design.html）：输入框旁的选择器据此渲染。"""

    mode: ApprovalMode
    default_mode: ApprovalMode
    allowed_modes: list[ApprovalMode]


class ThreadModelOut(BaseModel):
    """主模型（输入框旁的模型选择器据此渲染）。可选的模型按智能体的 Key 列出（GET /v1/models）。"""

    model: str
    default_model: str
    switchable: bool


class ThreadTaskOut(BaseModel):
    """开这段对话的定时任务。name 为空 = 任务已经删了。"""

    id: UUID
    name: str | None


class ThreadOut(BaseModel):
    id: UUID
    agent_id: UUID
    agent_slug: str
    agent_name: str
    agent_avatar_key: str
    agent_status: AgentStatus
    title: str
    title_source: TitleSource
    status: ThreadStatus
    parent_thread_id: UUID | None = None
    subagent_name: str | None = None
    memory: Literal["on", "off"] = "on"
    approval_mode: ApprovalMode | None = None
    approval: ThreadApprovalOut | None = None
    model: str | None = None
    model_choice: ThreadModelOut | None = None
    skills: list[str] = Field(default_factory=list, description="智能体现在启用的技能；列表里不带")
    acts_as: UUID | None = Field(
        default=None,
        description="以数字员工为权限的智能体是哪个数字员工；空 = 按使用者本人；列表里不带",
    )
    source_app: str | None = None
    workspace_dir: str = ""
    device: ThreadDeviceOut | None = None
    scheduled_task: ThreadTaskOut | None = Field(
        default=None, description="哪个定时任务开的；空 = 普通对话；列表里不带"
    )
    subagent_thread_count: int = 0
    active_run_id: UUID | None = None
    last_run: ThreadRunState | None = None
    message_count: int
    compact_count: int
    latest_state: dict[str, Any]
    created_at: datetime
    updated_at: datetime


THREAD_BATCH_MAX = 200


class ThreadBatchIn(BaseModel):
    ids: list[UUID] = Field(max_length=THREAD_BATCH_MAX)


class ThreadBriefOut(BaseModel):
    """给「出处」这类链接用：叫什么、点过去是哪个（子会话点到它的父会话）。"""

    id: UUID
    title: str
    parent_thread_id: UUID | None = None


class ThreadBatchOut(BaseModel):
    data: list[ThreadBriefOut]


class ThreadListOut(BaseModel):
    data: list[ThreadOut]
    next_cursor: str | None = None


class MessageOut(BaseModel):
    id: UUID
    thread_id: UUID
    run_id: UUID | None
    role: Literal["user", "assistant"]
    content: list[dict[str, Any]]
    created_at: datetime


class WorkspaceFile(BaseModel):
    path: str
    size: int
    modified_at: str | None = None
    etag: str | None = None


class WorkspaceFilesOut(BaseModel):
    """会话工作区里的文件（右侧「文件」面板）。子会话看的是父会话的工作区（共享）。"""

    configured: bool
    data: list[WorkspaceFile]
    truncated: bool = False


class SandboxFileIn(BaseModel):
    path: str = Field(min_length=2, max_length=1024, pattern=r"^/")
    content_b64: str


class SandboxExecIn(BaseModel):
    """在会话正在运行的评测档沙箱里执行一条命令（评测原地校验用）。"""

    command: str = Field(min_length=1, max_length=100_000)
    cwd: str | None = Field(default=None, pattern=r"^/")
    timeout_s: int | None = Field(default=None, gt=0)
    files: list[SandboxFileIn] = Field(default_factory=list, max_length=20)


class SandboxExecOut(BaseModel):
    exit_code: int | None
    output: str
    truncated: bool


class PreviewSessionOut(BaseModel):
    """文件预览站点的入口。base_url 以 / 结尾，文件地址 = base_url + 逐段编码的路径。"""

    base_url: str
    expires_at: datetime


class MessageListOut(BaseModel):
    """倒序分页：最新的在前，前端向上滚动加载更旧的。"""

    data: list[MessageOut]
    next_cursor: str | None = None


FeedbackReason = Literal["inaccurate", "misunderstood", "verbose", "wrong_action", "other"]
_REASON_TEXT = {
    "内容不准确": "inaccurate",
    "没理解我的意思": "misunderstood",
    "太啰嗦": "verbose",
    "操作有误": "wrong_action",
    "其他": "other",
}


class FeedbackIn(BaseModel):
    rating: Literal["up", "down"]
    reasons: list[Annotated[FeedbackReason, BeforeValidator(lambda v: _REASON_TEXT.get(v, v))]] = (
        Field(default_factory=list, max_length=10)
    )
    comment: str = Field(default="", max_length=2000)


class FeedbackOut(BaseModel):
    message_id: UUID
    rating: Literal["up", "down"]
    reasons: list[str] = []
    comment: str = ""


class FeedbackListOut(BaseModel):
    data: list[FeedbackOut]
