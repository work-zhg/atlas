"""dp_alert：一条告警。"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UUIDType
from sqlalchemy import Date, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["Alert", "AlertKind"]


class AlertKind(StrEnum):
    #: 到了最晚完成时间还没发布
    LATE = "late"
    #: 批次停住了：有任务失败，等人处理
    STUCK = "stuck"
    #: 行数和平时差很多，已经照常发布
    FLUCTUATION = "fluctuation"
    #: 导出清单变了，或者业务库连不上
    SOURCE = "source"
    #: 隔天对账发现前一天又多了数据，已经重跑
    RECOUNT = "recount"


class Alert(Timestamps, Base):
    __tablename__ = "dp_alert"
    __table_args__ = (Index("ix_dp_alert_created", "created_at"),)

    id: Mapped[int] = pk()
    alert_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    biz_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    batch_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 同一件事的标识
    dedupe_key: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
