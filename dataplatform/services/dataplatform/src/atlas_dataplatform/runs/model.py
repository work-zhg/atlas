"""TaskRun：一个任务在一个批次里的一次运行；RunAttempt：每领一次多一个。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from sqlalchemy import BigInteger, Date, Index, Integer, Text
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
    #: 等上游
    WAITING = "waiting"
    QUEUED = "queued"
    RUNNING = "running"
    #: 检查过了、正在换上去。单独一档：接手的人看到它，就知道要先查「换上去了没有」
    PUBLISHING = "publishing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


#: 被某个执行器领着的
ACTIVE = (RunStatus.RUNNING, RunStatus.PUBLISHING)


class FailureKind(StrEnum):
    """失败的种类：决定重不重试，也决定运维页面上怎么说。"""

    #: 连不上、超时、抖动
    TRANSIENT = "transient"
    #: 一直没有进展
    STALLED = "stalled"
    #: 账号不对、少了列、上游没有了
    CONFIG = "config"
    #: 检查不过
    CHECK = "check"
    #: 语句报错
    SQL = "sql"


class Outcome(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    #: 租约到期，被别人接走了
    SUPERSEDED = "superseded"


@dataclass(frozen=True)
class NewRun:
    """开批次时要建的一条。waits_for 是同一批次里要等的任务。"""

    task_uuid: UUID
    source_uuid: UUID | None
    waits_for: frozenset[UUID] = frozenset()
    #: 上游没有了之类：直接记失败，说明原因
    broken: str | None = None


@dataclass(frozen=True)
class PriorAttempt:
    """上一次尝试留下的东西：接手的人照着名字去找。"""

    attempt_no: int
    staging: str | None
    external_ref: str | None
    #: 正在换上去的时候断的
    publishing: bool
    rows_read: int | None = None
    rows_written: int | None = None
    borrowed_from: date | None = None


@dataclass(frozen=True)
class Lease:
    """「这条现在归我」的凭证。尝试号是关键：被别人领走后尝试号就变了，旧的凭证自动失效。"""

    run_uuid: UUID
    batch_uuid: UUID
    task_uuid: UUID
    biz_date: date
    attempt_no: int
    owner: str
    prior: PriorAttempt | None = None

    @property
    def tag(self) -> str:
        """这次尝试的名字，临时块、语句标签、Pod 都用它拼。"""
        return f"{self.run_uuid.hex}_a{self.attempt_no}"


@dataclass(frozen=True)
class Standing:
    """一个批次跑到哪了。"""

    total: int
    succeeded: int
    failed: int
    #: 还能往前走的：在跑、在排队、上游齐了等着放行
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
    #: 同步：读哪个业务库，限制同时一路
    source_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 第几次尝试，也是租约的凭证：只增不减
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: 这一轮自动重试过几次；人工重跑清零
    retries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_owner: Mapped[str | None] = mapped_column(Text, nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 最近一次有进展
    progress_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 重试要等到几点
    not_before: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    failure_kind: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class RunUpstream(Timestamps, Base):
    """这条运行等哪几条。开批次时抄下来的，之后发版改了上下游也不影响这一批。"""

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
    #: 临时块的名字。★ 先记在这里，再去分析库里开
    staging: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Pod 名或语句标签。★ 先记，再起 Pod、再发语句
    external_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 源头有多少行：搬之前数的，换上去之前改成最终的
    rows_read: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    rows_written: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    #: 快照借的是哪一天
    borrowed_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
