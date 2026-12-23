"""发布记录：某张表的某一天，现在是哪次运行的结果；和每次检查的结果。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from sqlalchemy import BigInteger, Boolean, Date, Index, Integer, Numeric, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["CheckRecord", "Filled", "Release"]


@dataclass(frozen=True)
class Filled:
    """把一天算进临时块之后的结果，给检查用。"""

    #: 源头那一天有多少行，给出上下限；None = 不是从别处搬来的（加工），不对行数
    #: ★ 是个范围：快照读的是会变的小表，数的时候和搬的时候之间可能有人加了一行。
    #:   搬之前、搬之后各数一次，落在两次之间就算对上；中间没人改的话两次相等，就是精确对账
    source_rows: tuple[int, int] | None = None
    #: 按天追加、写进去就不改的：这一天只会变多，不会变少
    append_only: bool = False
    #: 快照借的是哪一天
    borrowed_from: date | None = None


class Release(Timestamps, Base):
    __tablename__ = "dp_release"
    __table_args__ = (Index("uk_dp_release_table_date", "table_uuid", "biz_date", unique=True),)

    id: Mapped[int] = pk()
    release_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    table_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    biz_date: Mapped[date] = mapped_column(Date, nullable=False)
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    rows: Mapped[int] = mapped_column(BigInteger, nullable=False)
    borrowed_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    released_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


class CheckRecord(Timestamps, Base):
    __tablename__ = "dp_check_result"
    __table_args__ = (Index("ix_dp_check_result_run", "run_uuid", "attempt_no"),)

    id: Mapped[int] = pk()
    check_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    #: block / warn
    level: Mapped[str] = mapped_column(Text, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    expected: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    actual: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False, default="")
