"""节点协作的表：tf_node_session、tf_node_instruction。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Keys, Stamped

__all__ = ["Instruction", "InstructionKind", "InstructionStatus", "NodeSession", "SessionState"]

#: 数字员工在做 / 人接管了 / 提交了在等评审 / 流程终止了
type SessionState = Literal["active", "taken_over", "frozen", "stopped"]
#: 开工 / 按退回意见改 / 人说的 / 人接管后交还
type InstructionKind = Literal["kickoff", "revise", "human", "handback"]
type InstructionStatus = Literal["queued", "sent", "cancelled"]


class NodeSession(TenantOwned, Keys, Stamped, Base):
    """一个节点的会话：第一次投递时在 Atlas 建（挂流程空间），之后每轮复用；记最后开的 run，
    停下时取消它；状态决定还能不能开新 run。"""

    __tablename__ = "tf_node_session"

    node_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    process_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    atlas_thread_id: Mapped[str | None] = mapped_column(String(64))
    atlas_agent_id: Mapped[str | None] = mapped_column(String(64))
    #: 最后开的 run，停下时取消它
    last_run_id: Mapped[str | None] = mapped_column(String(64))
    #: 提交后要取消 last_run_id，取消成功清掉
    cancel_pending: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    state: Mapped[SessionState] = mapped_column(String(12), default="active", nullable=False)
    taken_by: Mapped[UUID | None] = mapped_column(UUIDType)

    __table_args__ = (
        CheckConstraint("state IN ('active','taken_over','frozen','stopped')", name="state_enum"),
        # 数字员工调表单工具时按会话号找节点
        Index("uq_tf_node_session_thread", "atlas_thread_id", unique=True),
    )


class Instruction(TenantOwned, Keys, Stamped, Base):
    """一条指令，对应 Atlas 的一个 run。开 run 时的幂等键是本行 uuid。"""

    __tablename__ = "tf_node_instruction"

    session_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("tf_node_session.uuid", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[InstructionKind] = mapped_column(String(10), nullable=False)
    round: Mapped[int] = mapped_column(Integer, nullable=False)
    #: 人发的、交还的；系统指令为空
    author: Mapped[UUID | None] = mapped_column(UUIDType)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    #: 人写的那句话：revise 的退回意见（页面上只给人看它，不看拼好的整段 text）
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[InstructionStatus] = mapped_column(String(10), default="queued", nullable=False)
    atlas_run_id: Mapped[str | None] = mapped_column(String(64))
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    #: 投递失败的最近一条原因（排着重试时给人看）
    last_error: Mapped[str | None] = mapped_column(String(300))

    __table_args__ = (
        CheckConstraint("kind IN ('kickoff','revise','human','handback')", name="kind_enum"),
        CheckConstraint("status IN ('queued','sent','cancelled')", name="status_enum"),
        Index("ix_tf_node_instruction_queue", "session_uuid", "status", "id"),
    )
