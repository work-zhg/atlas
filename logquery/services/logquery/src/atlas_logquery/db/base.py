"""表的公共底座。表定义在各自的领域包里。

★ 主键约定：id 自增，只在库内用；xxx_uuid 是逻辑主键（Python 侧生成 uuid7），引用和接口都用它。
  不建外键，引用由代码维护。
★ 没有一张表按企业分（不继承 TenantOwned）：只有查询记录，记的是运营人员做了什么。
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
