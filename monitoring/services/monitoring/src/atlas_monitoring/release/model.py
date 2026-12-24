"""mon_release：动一次规则文件记一行（发布、回滚、停用、启用）。"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import JSONType, UTCDateTime, UUIDType
from sqlalchemy import Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["IN_PROGRESS", "Release", "ReleaseAction", "ReleaseStatus"]

#: 正在进行的那一次占着的锁名：列上有唯一约束，所以全平台同时只有一次
IN_PROGRESS = "rules"


class ReleaseAction(StrEnum):
    PUBLISH = "publish"
    ROLLBACK = "rollback"
    DISABLE = "disable"
    ENABLE = "enable"


class ReleaseStatus(StrEnum):
    #: 文件写了，等 Prometheus 换上
    APPLYING = "applying"
    LIVE = "live"
    #: 没换上，已经放回上一版
    REVERTED = "reverted"


class Release(Timestamps, Base):
    __tablename__ = "mon_release"

    id: Mapped[int] = pk()
    release_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    config_uuid: Mapped[UUID] = mapped_column(UUIDType, index=True, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    #: 写进规则文件里的版本号，拿它问 Prometheus；还没写文件时是空的
    revision: Mapped[str] = mapped_column(Text, default="", nullable=False)
    #: 放回去要恢复成什么样：{state, live_version, name}
    before: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    author: Mapped[str] = mapped_column(Text, nullable=False)
    #: 为什么放回去了
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    lock: Mapped[str | None] = mapped_column(Text, unique=True, nullable=True)
