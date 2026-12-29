from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID, uuid4

from atlas_base import said, utcnow
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Unavailable
from ..i18n import t
from .models import KeyMaterial, WrappedMaterial
from .repository import MaterialRepository
from .rootkeys import RootKey, RootKeyring, RootKeyringError

__all__ = ["MaterialCache", "MaterialVault", "RootUsage"]


class MaterialCache:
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
    current: bool
    materials: int
    missing: bool = False


class MaterialVault:
    def __init__(self, session: AsyncSession, keyring: RootKeyring, cache: MaterialCache) -> None:
        self.repo = MaterialRepository(session)
        self.keyring = keyring
        self.cache = cache

    async def new_material(self, key_uuid: UUID, version: int) -> None:
        material = os.urandom(32)
        root = self.keyring.current()
        self.repo.add(
            KeyMaterial(
                material_uuid=uuid4(),
                key_uuid=key_uuid,
                version=version,
                sealed=WrappedMaterial(
                    root.root_id, root.wrap(material, WrappedMaterial.aad(key_uuid, version))
                ),
            )
        )
        self.cache.put(key_uuid, version, material)

    async def prefetch(self, versions: Iterable[tuple[UUID, int]]) -> None:
        missing = {v for v in versions if self.cache.get(*v) is None}
        if not missing:
            return
        rows = await self.repo.many(missing)
        for row in rows:
            root = self.keyring.get(row.root_id)
            if root is None:
                continue
            try:
                material = self._open(root, row)
            except RootKeyringError:
                continue
            self.cache.put(row.key_uuid, row.version, material)

    async def material(self, key_uuid: UUID, version: int) -> bytes:
        hit = self.cache.get(key_uuid, version)
        if hit is not None:
            return hit
        row = await self.repo.get(key_uuid, version)
        if row is None:
            raise Unavailable("MATERIAL_MISSING", t("material.missing"))
        root = self.keyring.get(row.root_id)
        if root is None:
            raise Unavailable(
                "ROOT_KEY_MISSING",
                t("material.rootMissing", root_id=row.root_id),
                root_id=row.root_id,
            )
        try:
            material = self._open(root, row)
        except RootKeyringError as exc:
            raise Unavailable("MATERIAL_UNWRAP_FAILED", said(exc)) from exc
        self.cache.put(key_uuid, version, material)
        return material

    @staticmethod
    def _open(root: RootKey, row: KeyMaterial) -> bytes:
        return root.unwrap(row.sealed.blob, WrappedMaterial.aad(row.key_uuid, row.version))

    async def destroy(self, key_uuid: UUID, version: int) -> None:
        await self.repo.delete(key_uuid, version)
        self.cache.drop(key_uuid, version)

    async def rewrap_root(self, batch: int = 50) -> int:
        current = self.keyring.current()
        rows = await self.repo.batch_not_wrapped_by(current.root_id, batch)
        for row in rows:
            old = self.keyring.get(row.root_id)
            if old is None:
                raise Unavailable(
                    "ROOT_KEY_MISSING",
                    t("material.cannotRewrap", root_id=row.root_id),
                    root_id=row.root_id,
                )
            aad = WrappedMaterial.aad(row.key_uuid, row.version)
            row.sealed = WrappedMaterial(current.root_id, current.wrap(self._open(old, row), aad))
            row.rewrapped_at = utcnow()
        await self.repo.flush()
        return len(rows)

    async def root_status(self) -> list[RootUsage]:
        counts = await self.repo.count_by_root()
        ids = self.keyring.ids()
        out = [RootUsage(r, i == 0, counts.get(r, 0)) for i, r in enumerate(ids)]
        out += [RootUsage(r, False, n, missing=True) for r, n in counts.items() if r not in ids]
        return out
