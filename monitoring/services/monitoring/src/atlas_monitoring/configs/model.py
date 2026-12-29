from __future__ import annotations

from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import JSONType, JSONTypeNullable, SpokenText, UUIDType
from sqlalchemy import Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from .definition import Definition

__all__ = ["Config", "ConfigState", "ConfigVersion"]


class ConfigState(StrEnum):
    DRAFT = "draft"
    ON = "on"
    OFF = "off"


class Config(Timestamps, Base):
    __tablename__ = "mon_config"

    id: Mapped[int] = pk()
    config_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    state: Mapped[str] = mapped_column(Text, default=ConfigState.DRAFT.value, nullable=False)
    live_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    draft: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)

    @property
    def draft_definition(self) -> Definition | None:
        return Definition.model_validate(self.draft) if self.draft else None


class ConfigVersion(Timestamps, Base):
    __tablename__ = "mon_config_version"
    __table_args__ = (Index("uk_mon_config_version", "config_uuid", "version", unique=True),)

    id: Mapped[int] = pk()
    config_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    definition: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    summary_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    changes = SpokenText("summary", "summary_text")
    author: Mapped[str] = mapped_column(Text, nullable=False)

    def read(self) -> Definition:
        return Definition.model_validate(self.definition)
