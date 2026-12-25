from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from atlas_base import utcnow
from atlas_servicekit import UTCDateTime, UUIDType
from sqlalchemy import Index, Integer, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, pk

__all__ = ["KeyMaterial", "WrappedMaterial"]


@dataclass(frozen=True)
class WrappedMaterial:
    root_id: str
    blob: bytes

    @staticmethod
    def aad(key_uuid: UUID, version: int) -> bytes:
        return f"{key_uuid}:{version}".encode()


class KeyMaterial(Base):
    __tablename__ = "kms_key_material"
    __table_args__ = (
        UniqueConstraint("key_uuid", "version", name="uk_material_version"),
        Index("ix_material_root", "root_id"),
    )

    id: Mapped[int] = pk()
    material_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    key_uuid: Mapped[UUID] = mapped_column(UUIDType)
    version: Mapped[int] = mapped_column(Integer)
    root_id: Mapped[str] = mapped_column(String(16))
    wrapped: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    rewrapped_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    @property
    def sealed(self) -> WrappedMaterial:
        return WrappedMaterial(self.root_id, self.wrapped)

    @sealed.setter
    def sealed(self, value: WrappedMaterial) -> None:
        self.root_id, self.wrapped = value.root_id, value.blob
