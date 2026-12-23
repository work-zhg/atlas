"""密钥材料的表。"""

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
    """包过的材料：用哪把根密钥包的，和 随机数 | 密文 | 校验码。"""

    root_id: str
    blob: bytes

    @staticmethod
    def aad(key_uuid: UUID, version: int) -> bytes:
        """附加数据：把密文钉在这一把密钥的这个版本上，搬到别处就解不开。"""
        return f"{key_uuid}:{version}".encode()


class KeyMaterial(Base):
    """一个版本的材料，销毁时删行。"""

    __tablename__ = "kms_key_material"
    __table_args__ = (
        UniqueConstraint("key_uuid", "version", name="uk_material_version"),
        # 换根时找还没换的、数每把根包了几份
        Index("ix_material_root", "root_id"),
    )

    id: Mapped[int] = pk()
    material_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    key_uuid: Mapped[UUID] = mapped_column(UUIDType)
    version: Mapped[int] = mapped_column(Integer)
    root_id: Mapped[str] = mapped_column(String(16))
    #: 随机数 | 密文 | 校验码
    wrapped: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    rewrapped_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    @property
    def sealed(self) -> WrappedMaterial:
        return WrappedMaterial(self.root_id, self.wrapped)

    @sealed.setter
    def sealed(self, value: WrappedMaterial) -> None:
        self.root_id, self.wrapped = value.root_id, value.blob
