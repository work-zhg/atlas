"""lq_query_record：查一次记一行。"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from sqlalchemy import Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["QueryRecord"]


class QueryRecord(Timestamps, Base):
    __tablename__ = "lq_query_record"
    __table_args__ = (Index("ix_lq_query_record_created_at", "created_at"),)

    id: Mapped[int] = pk()
    record_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    #: 谁查的：运营中心随请求签名带来的
    operator_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    operator_name: Mapped[str] = mapped_column(Text, nullable=False)
    #: 查了什么；没填的是空的
    request_id: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    service: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[str] = mapped_column(Text, nullable=False)
    range_start: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    range_end: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    #: 看到了几行；没查成是空的
    rows: Mapped[int | None] = mapped_column(Integer, nullable=True)
