from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import JSONTypeNullable, SpokenText, UTCDateTime, UUIDType
from sqlalchemy import BigInteger, Boolean, Date, Index, Integer, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = [
    "ACTIVE",
    "FailureKind",
    "Lease",
    "NewRun",
    "Outcome",
    "PriorAttempt",
    "RunAttempt",
    "RunStatus",
    "RunUpstream",
    "Standing",
    "TaskRun",
]


class RunStatus(StrEnum):
    WAITING = "waiting"
    QUEUED = "queued"
    RUNNING = "running"
    PUBLISHING = "publishing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


ACTIVE = (RunStatus.RUNNING, RunStatus.PUBLISHING)


class FailureKind(StrEnum):
    """失败的种类：决定重不重试，也决定运维页面上怎么说。"""

    TRANSIENT = "transient"
    STALLED = "stalled"
    CONFIG = "config"
    CHECK = "check"
    SQL = "sql"


class Outcome(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SUPERSEDED = "superseded"


@dataclass(frozen=True)
class NewRun:
    task_uuid: UUID
    source_uuid: UUID | None
    waits_for: frozenset[UUID] = frozenset()
    broken: str | None = None


@dataclass(frozen=True)
class PriorAttempt:
    attempt_no: int
    staging: str | None
    external_ref: str | None
    publishing: bool
    rows_read: int | None = None
    rows_written: int | None = None
    borrowed_from: date | None = None


@dataclass(frozen=True)
class Lease:
    run_uuid: UUID
    batch_uuid: UUID
    task_uuid: UUID
    biz_date: date
    attempt_no: int
    owner: str
    opened_at: datetime
    live: bool = False
    prior: PriorAttempt | None = None

    @property
    def tag(self) -> str:
        return f"{self.run_uuid.hex}_a{self.attempt_no}"


@dataclass(frozen=True)
class Standing:
    total: int
    succeeded: int
    failed: int
    movable: int

    @property
    def settled(self) -> bool:
        return self.movable == 0


class TaskRun(Timestamps, Base):
    __tablename__ = "dp_run"
    __table_args__ = (
        Index("uk_dp_run_batch_task", "batch_uuid", "task_uuid", unique=True),
        Index("ix_dp_run_claim", "status", "priority", "not_before"),
        Index("ix_dp_run_task", "task_uuid", "status"),
    )

    id: Mapped[int] = pk()
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    batch_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    task_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    biz_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    live: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    source_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    retries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_owner: Mapped[str | None] = mapped_column(Text, nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    progress_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    not_before: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    failure_kind: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("error", "error_text", most=4000)


class RunUpstream(Timestamps, Base):
    __tablename__ = "dp_run_upstream"
    __table_args__ = (Index("uk_dp_run_upstream", "run_uuid", "upstream_run_uuid", unique=True),)

    id: Mapped[int] = pk()
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    upstream_run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)


class RunAttempt(Timestamps, Base):
    __tablename__ = "dp_run_attempt"
    __table_args__ = (Index("uk_dp_run_attempt", "run_uuid", "attempt_no", unique=True),)

    id: Mapped[int] = pk()
    attempt_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    worker: Mapped[str] = mapped_column(Text, nullable=False)
    staging: Mapped[str | None] = mapped_column(Text, nullable=True)
    external_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    rows_read: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    rows_written: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    borrowed_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("error", "error_text", most=4000)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
