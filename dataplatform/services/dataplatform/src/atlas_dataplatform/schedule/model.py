"""批次、补数据。"""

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
]


class BatchKind(StrEnum):
    DAILY = "daily"
    BACKFILL = "backfill"

    @property
    def priority(self) -> int:
        """大的先跑：补数据不能把当天的挤到后面。"""
        return 100 if self is BatchKind.DAILY else 10


class BatchStatus(StrEnum):
    RUNNING = "running"
    DONE = "done"
    #: 有失败的，别的都跑完了：等人处理
    STUCK = "stuck"
    CANCELLED = "cancelled"


class BackfillStatus(StrEnum):
    RUNNING = "running"
    DONE = "done"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class BackfillPlan:
    #: 任务名，和表同名
    tasks: tuple[str, ...]
    date_from: date
    date_to: date
    with_downstream: bool
    reason: str


class Batch(Timestamps, Base):
    __tablename__ = "dp_batch"
    __table_args__ = (
        Index(
            "uk_dp_batch_daily", "biz_date", unique=True, postgresql_where=text("kind = 'daily'")
        ),
        Index("uk_dp_batch_backfill", "backfill_uuid", "biz_date", unique=True),
        Index("ix_dp_batch_status", "status"),
    )

    id: Mapped[int] = pk()
    batch_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    #: 说的是哪一天的事，不是哪一天跑的
    biz_date: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    backfill_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    #: 每日批次：隔天再对过一次账没有
    recounted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    def settle(self, *, total: int, succeeded: int, failed: int) -> None:
        """运行都有了结果：全成功是完成，有失败是停住（等人处理），其余是取消。"""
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
    #: 下一个要开的日期；空 = 开完了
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
