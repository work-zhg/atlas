from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from atlas_engine.contracts import ApprovalMode
from atlas_engine.contracts.approval import Decision
from atlas_engine.contracts.events import TraceEvent
from atlas_engine.contracts.permission import ApprovalKind
from atlas_servicekit import Said
from pydantic import BaseModel, Field

from ..domain.references import MAX_REFERENCES, Reference

RunStatus = Literal[
    "queued",
    "running",
    "succeeded",
    "failed",
    "cancelled",
    "interrupted",
    "suspended",
]


class RunCreate(BaseModel):
    """发消息 + 创建 run（文档 §11.2）。"""

    content: list[dict[str, Any]] = Field(
        min_length=1, description="Anthropic content blocks，如 [{'type':'text','text':'...'}]"
    )
    references: list[Reference] = Field(
        default_factory=list,
        max_length=MAX_REFERENCES,
        description="引用了哪些；存在消息的 content 里，类型是 reference",
    )
    approval_mode: ApprovalMode | None = None
    model: str | None = Field(default=None, min_length=1, max_length=128)
    interject: bool = Field(
        default=False,
        description="正在跑的时候算插话：做完手上这一批就交给模型。不写就返回「正在跑」",
    )


class PendingInputOut(BaseModel):
    """运行中途插的一句话。waiting 还没交给模型；returned 运行没跑完，退回来由用户决定发不发。"""

    id: UUID
    run_id: UUID
    content: list[dict[str, Any]]
    status: Literal["waiting", "returned"]
    created_at: datetime


class PendingInputList(BaseModel):
    data: list[PendingInputOut]


class PendingInputChange(BaseModel):
    content: list[dict[str, Any]] = Field(min_length=1)


class QuestionAnswerIn(BaseModel):
    """ask_user_question 一题的答案。两项都空 = 这题跳过，交给智能体定。"""

    selected: list[str] = Field(default_factory=list, max_length=4)
    other: str | None = Field(default=None, max_length=500)


class ApprovalDecision(BaseModel):
    """§12.2：批准或拒绝。expired 由服务端判定，不接受客户端提交。"""

    decision: Literal["approved", "rejected"]
    approval_mode: Literal["manual", "auto"] | None = None
    feedback: str | None = Field(default=None, max_length=4000)
    answers: list[QuestionAnswerIn] | None = Field(default=None, max_length=4)


class PendingApproval(BaseModel):
    """挂起中的确认。刷新页面后前端靠它把弹窗恢复出来。"""

    id: UUID
    tool_name: str
    args: dict[str, Any]
    kind: ApprovalKind = "tool"
    reason: Said | None = None
    execution_modes: list[ApprovalMode] | None = None
    created_at: datetime


class PendingApprovalList(BaseModel):
    data: list[PendingApproval]


class SettledApproval(BaseModel):
    approval_id: UUID
    decision: Decision
    approval_mode: ApprovalMode | None = None


class SettledApprovalList(BaseModel):
    data: list[SettledApproval]


class ApprovalOut(BaseModel):
    approval_id: UUID
    run_id: UUID
    decision: Decision


class RunAccepted(BaseModel):
    run_id: UUID
    message_id: UUID
    status: RunStatus | Literal["waiting"] = Field(
        description="waiting 是插话：排在这次运行里，message_id 是这句插话的编号"
    )


class RunOut(BaseModel):
    id: UUID
    thread_id: UUID
    parent_run_id: UUID | None = None
    status: RunStatus
    awaiting_user: bool = False
    error_kind: str | None
    error_message: Said | None
    last_seq: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    thinking_tokens: int
    total_tokens: int
    step_count: int = 0
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class RunTraceOut(BaseModel):
    """一轮的归档轨迹（含子 run），按 thread_seq 正序。

    ★ 不含 message.delta（归档时就滤掉了），正文由 message.completed 一次给全。
    ★ 空列表 = 归档已被清理，前端退回只显示消息正文。
    """

    data: list[TraceEvent]
