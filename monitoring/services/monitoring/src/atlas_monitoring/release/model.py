from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import JSONType, JSONTypeNullable, SpokenText, UTCDateTime, UUIDType
from sqlalchemy import Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["IN_PROGRESS", "Release", "ReleaseAction", "ReleaseStatus"]

IN_PROGRESS = "rules"


class ReleaseAction(StrEnum):
    PUBLISH = "publish"
    ROLLBACK = "rollback"
    DISABLE = "disable"
    ENABLE = "enable"


class ReleaseStatus(StrEnum):
    APPLYING = "applying"
    LIVE = "live"
    REVERTED = "reverted"


class Release(Timestamps, Base):
    __tablename__ = "mon_release"

    id: Mapped[int] = pk()
    release_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    config_uuid: Mapped[UUID] = mapped_column(UUIDType, index=True, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    revision: Mapped[str] = mapped_column(Text, default="", nullable=False)
    before: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    author: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reason_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    why = SpokenText("reason", "reason_text")
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    lock: Mapped[str | None] = mapped_column(Text, unique=True, nullable=True)
