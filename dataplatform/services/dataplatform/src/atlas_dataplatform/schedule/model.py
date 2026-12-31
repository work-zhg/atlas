from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from sqlalchemy import Boolean, Date, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = [
    "Backfill",
    "BackfillPlan",
    "BackfillStatus",
    "BackfillTask",
    "Batch",
    "BatchKind",
    "BatchStatus",
    "LiveRounds",
]


class BatchKind(StrEnum):
    DAILY = "daily"
    LIVE = "live"
    BACKFILL = "backfill"

    @property
    def priority(self) -> int:
        return _PRIORITY[self]


_PRIORITY = {BatchKind.DAILY: 100, BatchKind.LIVE: 50, BatchKind.BACKFILL: 10}


class BatchStatus(StrEnum):
    RUNNING = "running"
    DONE = "done"
    STUCK = "stuck"
    CANCELLED = "cancelled"


class BackfillStatus(StrEnum):
    RUNNING = "running"
    DONE = "done"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class BackfillPlan:
    tasks: tuple[str, ...]
    date_from: date
    date_to: date
    with_downstream: bool
    reason: str


@dataclass(frozen=True)
class LiveRounds:
    last_opened_at: datetime
    running: bool


class Batch(Timestamps, Base):
    __tablename__ = "dp_batch"
    __table_args__ = (
        Index(
            "uk_dp_batch_daily", "biz_date", unique=True, postgresql_where=text("kind = 'daily'")
        ),
        Index(
            "uk_dp_batch_live",
            "biz_date",
            unique=True,
            postgresql_where=text("kind = 'live' AND status = 'running'"),
        ),
        Index("uk_dp_batch_backfill", "backfill_uuid", "biz_date", unique=True),
        Index("ix_dp_batch_status", "status"),
    )

    id: Mapped[int] = pk()
    batch_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    biz_date: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    backfill_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    recounted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    reopened_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    @property
    def opened_at(self) -> datetime:
        return self.reopened_at or self.created_at

    def settle(self, *, total: int, succeeded: int, failed: int) -> None:
        if succeeded == total:
            status = BatchStatus.DONE
        else:
            status = BatchStatus.STUCK if failed else BatchStatus.CANCELLED
        self.status, self.finished_at = status.value, utcnow()


class Backfill(Timestamps, Base):
    __tablename__ = "dp_backfill"

    id: Mapped[int] = pk()
    backfill_uuid: Mapped[UUID] = mapped_column(
        UUIDType, unique=True, default=uuid7, nullable=False
    )
    date_from: Mapped[date] = mapped_column(Date, nullable=False)
    date_to: Mapped[date] = mapped_column(Date, nullable=False)
    next_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    with_downstream: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    operator: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, index=True)


class BackfillTask(Timestamps, Base):
    __tablename__ = "dp_backfill_task"
    __table_args__ = (Index("uk_dp_backfill_task", "backfill_uuid", "task_uuid", unique=True),)

    id: Mapped[int] = pk()
    backfill_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    task_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
