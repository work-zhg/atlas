"""主题的版本号和大小（§3.3）。

主题里的条目有任何变化（新增、删除、移动、撤销、恢复、拆分），或主题的描述、扩展属性变了，
版本号就变。一次操作从实例计数器取一个新值，写给所有受影响的主题；写入返回每个受影响主题
写入前、写入后的版本号，客户端据此判断本地内容是否最新（§5.5）。
"""

from __future__ import annotations

from collections.abc import Iterable

from ..db.models import MemoryInstance, Topic
from .repository import ContentRepository
from .values import TopicChange

__all__ = ["TopicVersioning"]


class TopicVersioning:
    def __init__(self, repo: ContentRepository) -> None:
        self._repo = repo

    async def touch(
        self, inst: MemoryInstance, topics: Iterable[Topic], *, recount: bool = True
    ) -> list[TopicChange]:
        """给受影响的主题换一个新版本号（同一次操作共用一个值），按需重算大小。"""
        unique = list({t.uuid: t for t in topics}.values())
        if not unique:
            return []
        if recount:
            await self.recount([t for t in unique if t.status == "active"])
        version = inst.next_version()
        changes = [TopicChange(t.code, t.version, version) for t in unique]
        for t in unique:
            t.version = version
        return changes

    async def recount(self, topics: list[Topic]) -> None:
        if not topics:
            return
        sizes = await self._repo.sizes(topics)
        for t in topics:
            t.entry_count, t.char_count = sizes.get(t.uuid, (0, 0))
