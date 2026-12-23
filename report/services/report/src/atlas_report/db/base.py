"""表的公共底座。表定义在各自的领域包里：rp_connection 在 connections/，rp_dataset* 在 datasets/，
rp_dashboard、rp_chart、rp_filter、rp_dashboard_star 在 dashboards/。

★ 主键约定：id 自增，只在库内用；xxx_uuid 是逻辑主键（Python 侧生成 uuid7），引用和接口都用它。
  不建外键，引用由代码维护。
★ 时间一律 UTC；每张表都带 tenant_uuid（TenantOwned），查询按当前企业自动过滤。
"""

from __future__ import annotations

from datetime import datetime

from atlas_base import utcnow
from atlas_servicekit import UTCDateTime
from sqlalchemy import BigInteger, MetaData
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

__all__ = ["Base", "Timestamps", "pk"]

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def pk() -> Mapped[int]:
    return mapped_column(BigInteger, primary_key=True, autoincrement=True)


class Timestamps:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )
