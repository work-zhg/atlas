"""密钥材料（c4-model/kms/code-material.html）：钥匙本身。

每个密钥版本一份 32 字节的随机数。从不以明文落库：生成后马上用当前根密钥包一层（AES-256-GCM，
附加数据是「密钥 uuid:版本号」，抄到别的行就解不开），存进 kms_key_material。用到时取出来、用根密钥
解开，放进本进程内存，之后同一版本直接用内存里的；进程重启就重新解。

★ 内存里的材料不过期、不和库同步：能不能用由加解密每次查版本状态决定。销毁时删行并清本进程内存；
  别的副本内存里可能还有，但已销毁的版本不会走到取材料这一步。
★ 换根只重新包材料（几十行），材料本身不变，应用里的密文一个字都不用改。
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    delete,
    func,
    select,
    tuple_,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, pk
from ..db.types import UTCDateTime, UUIDType, utcnow
from ..errors import Unavailable
from .rootkeys import RootKeyring, RootKeyringError

__all__ = ["KeyMaterial", "MaterialCache", "MaterialVault", "RootUsage"]


class KeyMaterial(Base):
    """包过的版本材料（值对象 WrappedMaterial）。销毁时删行。"""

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


def _aad(key_uuid: UUID, version: int) -> bytes:
    return f"{key_uuid}:{version}".encode()


class MaterialCache:
    """解开的材料，进程级共享。一份 32 字节、总共几十份，常驻内存。"""

    def __init__(self) -> None:
        self._entries: dict[tuple[UUID, int], bytes] = {}

    def get(self, key_uuid: UUID, version: int) -> bytes | None:
        return self._entries.get((key_uuid, version))

    def put(self, key_uuid: UUID, version: int, material: bytes) -> None:
        self._entries[(key_uuid, version)] = material

    def drop(self, key_uuid: UUID, version: int) -> None:
        self._entries.pop((key_uuid, version), None)


@dataclass(frozen=True)
class RootUsage:
    root_id: str
    #: 文件里的第一把：包新材料用
    current: bool
    #: 包着几份材料
    materials: int
    #: 库里有它包的材料，文件里却没有它：这些材料解不开（换根没做完就把它删了）
    missing: bool = False


class MaterialVault:
    def __init__(self, session: AsyncSession, keyring: RootKeyring, cache: MaterialCache) -> None:
        self.session = session
        self.keyring = keyring
        self.cache = cache

    async def new_material(self, key_uuid: UUID, version: int) -> None:
        """生成 32 字节随机材料，用当前根密钥包好落库。"""
        material = os.urandom(32)
        root = self.keyring.current()
        self.session.add(
            KeyMaterial(
                material_uuid=uuid4(),
                key_uuid=key_uuid,
                version=version,
                root_id=root.root_id,
                wrapped=root.wrap(material, _aad(key_uuid, version)),
            )
        )
        self.cache.put(key_uuid, version, material)

    async def prefetch(self, versions: Iterable[tuple[UUID, int]]) -> None:
        """这几个版本的材料里内存中还没有的，一次取来解开放进缓存。

        取不到、解不开的跳过：真用到它时由 material 报明确的错。
        """
        missing = {v for v in versions if self.cache.get(*v) is None}
        if not missing:
            return
        rows = await self.session.scalars(
            select(KeyMaterial).where(
                tuple_(KeyMaterial.key_uuid, KeyMaterial.version).in_(missing)
            )
        )
        for row in rows:
            root = self.keyring.get(row.root_id)
            if root is None:
                continue
            try:
                material = root.unwrap(row.wrapped, _aad(row.key_uuid, row.version))
            except RootKeyringError:
                continue
            self.cache.put(row.key_uuid, row.version, material)

    async def material(self, key_uuid: UUID, version: int) -> bytes:
        hit = self.cache.get(key_uuid, version)
        if hit is not None:
            return hit
        row = await self.session.scalar(
            select(KeyMaterial).where(
                KeyMaterial.key_uuid == key_uuid, KeyMaterial.version == version
            )
        )
        if row is None:
            raise Unavailable("MATERIAL_MISSING", "这个版本的材料不见了")
        root = self.keyring.get(row.root_id)
        if root is None:
            raise Unavailable(
                "ROOT_KEY_MISSING",
                f"包这份材料的根密钥 {row.root_id} 不在根密钥文件里",
                root_id=row.root_id,
            )
        try:
            material = root.unwrap(row.wrapped, _aad(key_uuid, version))
        except RootKeyringError as exc:
            raise Unavailable("MATERIAL_UNWRAP_FAILED", str(exc)) from exc
        self.cache.put(key_uuid, version, material)
        return material

    async def destroy(self, key_uuid: UUID, version: int) -> None:
        await self.session.execute(
            delete(KeyMaterial).where(
                KeyMaterial.key_uuid == key_uuid, KeyMaterial.version == version
            )
        )
        self.cache.drop(key_uuid, version)

    async def rewrap_root(self, batch: int = 50) -> int:
        """把一批不是当前根密钥包的材料改用当前的重新包。返回这一批换了几份；0 = 换完了。
        可以中断后接着跑；两个副本同时跑时各拿各的行（SKIP LOCKED）。"""
        current = self.keyring.current()
        rows = list(
            await self.session.scalars(
                select(KeyMaterial)
                .where(KeyMaterial.root_id != current.root_id)
                .order_by(KeyMaterial.id)
                .limit(batch)
                .with_for_update(skip_locked=True)
            )
        )
        for row in rows:
            old = self.keyring.get(row.root_id)
            if old is None:
                raise Unavailable(
                    "ROOT_KEY_MISSING",
                    f"根密钥 {row.root_id} 不在文件里，它包的材料没法重新包",
                    root_id=row.root_id,
                )
            aad = _aad(row.key_uuid, row.version)
            row.wrapped = current.wrap(old.unwrap(row.wrapped, aad), aad)
            row.root_id = current.root_id
            row.rewrapped_at = utcnow()
        await self.session.flush()
        return len(rows)

    async def root_status(self) -> list[RootUsage]:
        counts = dict(
            (
                await self.session.execute(
                    select(KeyMaterial.root_id, func.count()).group_by(KeyMaterial.root_id)
                )
            ).all()
        )
        ids = self.keyring.ids()
        out = [RootUsage(r, i == 0, int(counts.get(r, 0))) for i, r in enumerate(ids)]
        out += [
            RootUsage(r, False, int(n), missing=True) for r, n in counts.items() if r not in ids
        ]
        return out
