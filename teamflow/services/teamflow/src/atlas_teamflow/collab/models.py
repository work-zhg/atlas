from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from atlas_servicekit import JSONTypeNullable, SpokenText, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Keys, Stamped

__all__ = ["Instruction", "InstructionKind", "InstructionStatus", "NodeSession", "SessionState"]

type SessionState = Literal["active", "taken_over", "frozen", "stopped"]
type InstructionKind = Literal["kickoff", "revise", "human", "handback"]
type InstructionStatus = Literal["queued", "sent", "cancelled"]


class NodeSession(TenantOwned, Keys, Stamped, Base):
    __tablename__ = "tf_node_session"

    node_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    process_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    atlas_thread_id: Mapped[str | None] = mapped_column(String(64))
    atlas_agent_id: Mapped[str | None] = mapped_column(String(64))
    last_run_id: Mapped[str | None] = mapped_column(String(64))
    cancel_pending: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    state: Mapped[SessionState] = mapped_column(String(12), default="active", nullable=False)
    taken_by: Mapped[UUID | None] = mapped_column(UUIDType)

    __table_args__ = (
        CheckConstraint("state IN ('active','taken_over','frozen','stopped')", name="state_enum"),
        Index("uq_tf_node_session_thread", "atlas_thread_id", unique=True),
    )


class Instruction(TenantOwned, Keys, Stamped, Base):
    __tablename__ = "tf_node_instruction"

    session_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("tf_node_session.uuid", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[InstructionKind] = mapped_column(String(10), nullable=False)
    round: Mapped[int] = mapped_column(Integer, nullable=False)
    author: Mapped[UUID | None] = mapped_column(UUIDType)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[InstructionStatus] = mapped_column(String(10), default="queued", nullable=False)
    atlas_run_id: Mapped[str | None] = mapped_column(String(64))
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_error: Mapped[str | None] = mapped_column(String(300))
    last_error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("last_error", "last_error_text", most=300)

    __table_args__ = (
        CheckConstraint("kind IN ('kickoff','revise','human','handback')", name="kind_enum"),
        CheckConstraint("status IN ('queued','sent','cancelled')", name="status_enum"),
        Index("ix_tf_node_instruction_queue", "session_uuid", "status", "id"),
    )
