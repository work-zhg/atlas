from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import JSONTypeNullable, SpokenText, UTCDateTime, UUIDType
from sqlalchemy import BigInteger, Boolean, Date, Index, Integer, Numeric, Text, true
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["CheckRecord", "Filled", "Release"]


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
    data_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    settled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    source_mark: Mapped[str | None] = mapped_column(Text, nullable=True)
    released_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


@dataclass(frozen=True)
class Filled:
    source_rows: tuple[int, int] | None = None
    append_only: bool = False
    borrowed_from: date | None = None
    source_mark: str | None = None
    kept: Release | None = None


class CheckRecord(Timestamps, Base):
    __tablename__ = "dp_check_result"
    __table_args__ = (Index("ix_dp_check_result_run", "run_uuid", "attempt_no"),)

    id: Mapped[int] = pk()
    check_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[str] = mapped_column(Text, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    expected: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    actual: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    message_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    finding = SpokenText("message", "message_text")
