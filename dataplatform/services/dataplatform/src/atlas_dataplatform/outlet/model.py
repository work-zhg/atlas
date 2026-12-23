"""dp_outlet：一个企业的发布库；dp_closed_tenant：已关闭企业的名单。

★ 只记库名、账号名、视图是哪一版、报表平台那边的连接编号，不记密码：只有报表平台要用它，存在那边
  （KMS 加密）就够，多存一处多一处泄露。要换就重新生成一个。
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["ClosedTenant", "Outlet", "OutletStatus", "account_name", "database_name"]


class OutletStatus(StrEnum):
    #: 开通到一半，OutletSync 会接着做
    OPENING = "opening"
    OPEN = "open"
    CLOSING = "closing"


def database_name(tenant_uuid: UUID) -> str:
    return f"mart_{tenant_uuid.hex}"


def account_name(tenant_uuid: UUID) -> str:
    return f"rpt_{tenant_uuid.hex}"


class Outlet(TenantOwned, Timestamps, Base):
    __tablename__ = "dp_outlet"
    __table_args__ = (Index("ix_dp_outlet_status", "status"),)

    id: Mapped[int] = pk()
    outlet_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    #: 一个企业一个
    tenant_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    db_name: Mapped[str] = mapped_column(Text, nullable=False)
    account: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    #: 视图是按哪一版表定义建的（指纹）；空 = 还没建过
    views_version: Mapped[str] = mapped_column(Text, nullable=False, default="")
    connection_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    registered_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class ClosedTenant(Timestamps, Base):
    """★ 平台的名单，不是企业的数据（不是 TenantOwned）：企业删干净之后还要靠它挡住漏网的行。"""

    __tablename__ = "dp_closed_tenant"

    id: Mapped[int] = pk()
    #: 哪个企业。它自己就是逻辑主键
    tenant_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False)
    closed_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    #: 清到哪张表了（按表名排序）；空 = 从头开始
    purge_cursor: Mapped[str] = mapped_column(Text, nullable=False, default="")
    #: 数据删干净的时间
    purged_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 过一段时间又清了一遍的时间
    swept_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
