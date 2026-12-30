from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from atlas_base import SOURCE_LOCALE, utcnow
from atlas_servicekit import JSONType, SpokenJSON, UTCDateTime, UUIDType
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

type ReviewStage = Literal["exit", "admit"]
type Decision = Literal["approve", "reject"]

NODE_STATUSES = tuple(NodeStatus)


class Process(TenantOwned, Keys, Stamped, Base):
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
    locale: Mapped[str] = mapped_column(
        String(16), default=SOURCE_LOCALE, server_default=SOURCE_LOCALE, nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    event_seq: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    form_values: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    source_thread: Mapped[str | None] = mapped_column(String(64))

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "no", name="uq_tf_process_no"),
        CheckConstraint(check_in("status", ProcessStatus), name="status_enum"),
    )


class ProcessNode(TenantOwned, Keys, Base):
    __tablename__ = "tf_process_node"

    process_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("tf_process.uuid", ondelete="CASCADE"), nullable=False, index=True
    )
    node_id: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    exec_role: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=NodeStatus.PENDING, nullable=False)
    round: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    atlas_agent_id: Mapped[str | None] = mapped_column(String(64))
    agent_uid: Mapped[UUID | None] = mapped_column(UUIDType)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    passed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    __table_args__ = (
        UniqueConstraint("process_uuid", "node_id", name="uq_tf_process_node"),
        CheckConstraint(check_in("status", NodeStatus), name="status_enum"),
    )

    def lock_agent(self, agent: tuple[Any, str, UUID | None] | None) -> None:
        self.atlas_agent_id = agent[1] if agent else None
        self.agent_uid = agent[2] if agent else None


class Submission(TenantOwned, Keys, Stamped, Base):
    __tablename__ = "tf_submission"

    node_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("tf_process_node.uuid", ondelete="CASCADE"), nullable=False
    )
    round: Mapped[int] = mapped_column(Integer, nullable=False)
    paths: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
    submitted_by: Mapped[UUID] = mapped_column(UUIDType, nullable=False)

    __table_args__ = (UniqueConstraint("node_uuid", "round", name="uq_tf_submission"),)


class ReviewRound(TenantOwned, Keys, Stamped, Base):
    __tablename__ = "tf_review_round"

    node_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("tf_process_node.uuid", ondelete="CASCADE"), nullable=False, index=True
    )
    stage: Mapped[ReviewStage] = mapped_column(String(8), nullable=False)
    round: Mapped[int] = mapped_column(Integer, nullable=False)
    roles: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
    rule: Mapped[ReviewRule] = mapped_column(String(4), nullable=False)
    reviewers: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
    submissions: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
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
    return_to: Mapped[str | None] = mapped_column(String(32))

    __table_args__ = (UniqueConstraint("review_uuid", "reviewer", name="uq_tf_vote"),)


class ProcessEvent(TenantOwned, Keys, Stamped, Base):
    __tablename__ = "tf_process_event"

    process_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("tf_process.uuid", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    node_id: Mapped[str | None] = mapped_column(String(32))
    actor: Mapped[UUID | None] = mapped_column(UUIDType)
    data: Mapped[dict[str, Any]] = mapped_column(SpokenJSON, nullable=False)

    __table_args__ = (UniqueConstraint("process_uuid", "seq", name="uq_tf_process_event"),)
