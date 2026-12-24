"""流程运行的表：tf_process、tf_process_node、tf_submission、tf_review_round、tf_vote、
tf_process_event。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from atlas_base import utcnow
from atlas_servicekit import JSONType, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Keys, Stamped
from ..structure import ReviewRule
from .status import NodeStatus, ProcessStatus, ReviewStatus, check_in

__all__ = [
    "NODE_STATUSES",
    "Decision",
    "Process",
    "ProcessEvent",
    "ProcessNode",
    "ReviewRound",
    "ReviewStage",
    "Submission",
    "Vote",
]

#: 准出 / 准入
type ReviewStage = Literal["exit", "admit"]
type Decision = Literal["approve", "reject"]

#: 节点的七种状态（定义在 status.py；保留这个名字给旧引用）
NODE_STATUSES = tuple(NodeStatus)


class Process(TenantOwned, Keys, Stamped, Base):
    """一条流程：编号在租户内递增（F-1024）；发起时锁模板版本、绑定流程空间。"""

    __tablename__ = "tf_process"

    no: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    team_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    project_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    template_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    template_version_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    space_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=ProcessStatus.RUNNING, nullable=False)
    started_by: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    #: 流程内事件序号，在流程行锁内递增
    event_seq: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    #: 流程表单的值 {字段标识: 存的值}，按锁定版本的表单定义解释；改表单也锁流程行
    form_values: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "no", name="uq_tf_process_no"),
        CheckConstraint(check_in("status", ProcessStatus), name="status_enum"),
    )


class ProcessNode(TenantOwned, Keys, Base):
    """流程里的一个节点：状态和轮次；数字员工在第一次开工时锁定，之后每轮都是它。"""

    __tablename__ = "tf_process_node"

    process_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("tf_process.uuid", ondelete="CASCADE"), nullable=False, index=True
    )
    node_id: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    exec_role: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=NodeStatus.PENDING, nullable=False)
    #: 第几轮（每次回到人机协同 +1）
    round: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    #: 执行的数字员工（Atlas 智能体编号），第一次开工时锁定
    atlas_agent_id: Mapped[str | None] = mapped_column(String(64))
    #: 这个数字员工在用户中心的用户 id，和 atlas_agent_id 一起锁定；数字员工调表单工具时核对
    agent_uid: Mapped[UUID | None] = mapped_column(UUIDType)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    passed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    __table_args__ = (
        UniqueConstraint("process_uuid", "node_id", name="uq_tf_process_node"),
        CheckConstraint(check_in("status", NodeStatus), name="status_enum"),
    )

    def lock_agent(self, agent: tuple[Any, str, UUID | None] | None) -> None:
        """锁定执行的数字员工（角色表里的一项）；团队没有可用的就先空着，投递时再补锁。"""
        self.atlas_agent_id = agent[1] if agent else None
        self.agent_uid = agent[2] if agent else None


class Submission(TenantOwned, Keys, Stamped, Base):
    """一次提交：第几轮、从流程空间选了哪些文件。只记路径，不存内容、不做版本。"""

    __tablename__ = "tf_submission"

    node_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("tf_process_node.uuid", ondelete="CASCADE"), nullable=False
    )
    round: Mapped[int] = mapped_column(Integer, nullable=False)
    paths: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
    submitted_by: Mapped[UUID] = mapped_column(UUIDType, nullable=False)

    __table_args__ = (UniqueConstraint("node_uuid", "round", name="uq_tf_submission"),)


class ReviewRound(TenantOwned, Keys, Stamped, Base):
    """一轮评审：准出审本节点这一轮的提交，准入审上游各自最近一次的提交（挂在下游节点上）。"""

    __tablename__ = "tf_review_round"

    node_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("tf_process_node.uuid", ondelete="CASCADE"), nullable=False, index=True
    )
    stage: Mapped[ReviewStage] = mapped_column(String(8), nullable=False)
    round: Mapped[int] = mapped_column(Integer, nullable=False)
    roles: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
    rule: Mapped[ReviewRule] = mapped_column(String(4), nullable=False)
    #: 开评审时锁定的评审人（uid 字符串）
    reviewers: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
    #: 审的提交（submission uuid 字符串）
    submissions: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
    #: open / approved / rejected / cancelled
    status: Mapped[str] = mapped_column(String(10), default=ReviewStatus.OPEN, nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    __table_args__ = (
        CheckConstraint("stage IN ('exit','admit')", name="stage_enum"),
        CheckConstraint(check_in("status", ReviewStatus), name="status_enum"),
    )

    def close(self, status: ReviewStatus) -> None:
        self.status, self.closed_at = status, utcnow()


class Vote(TenantOwned, Keys, Stamped, Base):
    __tablename__ = "tf_vote"

    review_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("tf_review_round.uuid", ondelete="CASCADE"), nullable=False
    )
    reviewer: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    decision: Mapped[Decision] = mapped_column(String(8), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    #: 打回到哪个祖先节点（node_id）
    return_to: Mapped[str | None] = mapped_column(String(32))

    __table_args__ = (UniqueConstraint("review_uuid", "reviewer", name="uq_tf_vote"),)


class ProcessEvent(TenantOwned, Keys, Stamped, Base):
    """流程事件：只追加。追溯、实时推送（流程内 seq 作游标）、待办与通知（全局 id 作游标）
    的来源。"""

    __tablename__ = "tf_process_event"

    process_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("tf_process.uuid", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    node_id: Mapped[str | None] = mapped_column(String(32))
    #: 人；数字员工、系统为空
    actor: Mapped[UUID | None] = mapped_column(UUIDType)
    #: 摘要，和 to（该告诉谁：uid 字符串列表）
    data: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)

    __table_args__ = (UniqueConstraint("process_uuid", "seq", name="uq_tf_process_event"),)
