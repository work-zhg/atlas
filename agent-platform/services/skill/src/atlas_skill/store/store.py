from __future__ import annotations

import asyncio
import logging

from .layout import StorageLayout
from .objects import SkillStorage

logger = logging.getLogger(__name__)

__all__ = ["CopyVerification", "SkillStore"]


class CopyVerification:
    def __init__(self, objects: SkillStorage) -> None:
        self._objects = objects

    def before(self, dst: str) -> None:
        residue = self._objects.list_keys(dst)
        if residue:
            logger.warning("清理 %s 下上次失败的残留：%d 个对象", dst, len(residue))
            self._objects.delete_tree(dst)

    def after(self, dst: str, copied: int, expected: int) -> None:
        if copied != expected:
            self._objects.delete_tree(dst)
            raise RuntimeError(f"拷贝到 {dst} 的对象数 {copied} ≠ 包内文件数 {expected}")


class SkillStore:
    def __init__(self, objects: SkillStorage) -> None:
        self.objects = objects

    async def put_draft(self, upload_id: str, files: dict[str, bytes]) -> str:
        prefix = StorageLayout.draft(upload_id)
        await asyncio.to_thread(self.objects.put_tree, prefix, files)
        return prefix

    async def publish(self, src: str, slug: str, version: int, file_count: int) -> str:
        dst = StorageLayout.published(slug, version)
        verify = CopyVerification(self.objects)

        def _copy() -> None:
            verify.before(dst)
            verify.after(dst, self.objects.copy_tree(src, dst), file_count)

        await asyncio.to_thread(_copy)
        return dst

    async def put_market(self, slug: str, version: int, files: dict[str, bytes]) -> str:
        prefix = StorageLayout.market(slug, version)

        def _put() -> None:
            CopyVerification(self.objects).before(prefix)
            self.objects.put_tree(prefix, files)

        await asyncio.to_thread(_put)
        return prefix

    async def delete(self, prefix: str) -> None:
        try:
            await asyncio.to_thread(self.objects.delete_tree, prefix)
        except Exception:
            logger.warning("删除 %s 失败（只留下孤儿对象）", prefix, exc_info=True)

    async def read(self, prefix: str, path: str) -> bytes:
        return await asyncio.to_thread(self.objects.get, f"{prefix}{path}")

    async def read_tree(self, prefix: str) -> dict[str, bytes]:
        return await asyncio.to_thread(self.objects.get_tree, prefix)

    async def read_legacy(self, slug: str, version: int) -> tuple[str, dict[str, bytes]]:
        prefix = StorageLayout.legacy(slug, version)
        return prefix, await self.read_tree(prefix)
