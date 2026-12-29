from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from atlas_base import utcnow
from atlas_servicekit import JSONType, UTCDateTime, UUIDType
from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Audited, Base, Keys, Stamped
from ..errors import Invalid
from ..i18n import t

__all__ = ["Category", "MarketCopy", "MarketStatus", "MarketTemplate", "MarketVersion"]

type MarketStatus = Literal["draft", "listed", "unlisted"]


class Category(StrEnum):
    """市场的分类，左侧二级菜单按它分。"""

    label: str

    def __new__(cls, code: str, label: str) -> Category:
        self = str.__new__(cls, code)
        self._value_, self.label = code, label
        return self

    RD = "rd", t("category.software")
    CONTENT = "content", t("category.content")
    LEGAL = "legal", t("category.legal")
    DATA = "data", t("category.data")

    @classmethod
    def parse(cls, value: str) -> Category:
        try:
            return cls(value)  # type: ignore[call-arg]
        except ValueError:
            raise Invalid("VALIDATION_FAILED", t("category.unknown")) from None


class MarketTemplate(Keys, Audited, Base):
    __tablename__ = "tf_market_template"

    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(16), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    who: Mapped[str | None] = mapped_column(String(100))
    icon: Mapped[str | None] = mapped_column(String(16))
    color: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[MarketStatus] = mapped_column(String(16), default="draft", nullable=False)
    draft: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    latest_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_by: Mapped[UUID | None] = mapped_column(UUIDType)

    __table_args__ = (
        CheckConstraint("status IN ('draft','listed','unlisted')", name="status_enum"),
        CheckConstraint("category IN ('rd','content','legal','data')", name="category_enum"),
    )


class MarketVersion(Keys, Stamped, Base):
    __tablename__ = "tf_market_version"

    market_template_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("tf_market_template.uuid"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    structure: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    published_by: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    published_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("market_template_uuid", "version", name="uq_tf_market_version"),
    )


class MarketCopy(Keys, Stamped, Base):
    __tablename__ = "tf_market_copy"

    market_template_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("tf_market_template.uuid"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    tenant_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    team_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    copied_by: Mapped[UUID] = mapped_column(UUIDType, nullable=False)

    __table_args__ = (Index("ix_tf_market_copy_template", "market_template_uuid", "tenant_uuid"),)
