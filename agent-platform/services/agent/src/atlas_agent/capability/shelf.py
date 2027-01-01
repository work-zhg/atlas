from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING

from atlas_engine.contracts import SkillRef
from atlas_engine.contracts.spec import SkillRefSpec

from ..errors import CapabilityUnavailable
from ..providers.filesystem.skill_copy import SkillResolver, seed_session_skills
from ..skills import skill_directory

if TYPE_CHECKING:
    from ..providers.filesystem import Workspace
    from ..providers.filesystem.skill_copy import SkillMeta
    from ..settings import Settings

__all__ = ["SkillShelf"]

logger = logging.getLogger(__name__)

_BODY_LINES = 2000


class SkillShelf:
    def __init__(self, settings: Settings, workspace: Workspace | None) -> None:
        self._settings = settings
        self._workspace = workspace

    async def place(self, skills: Sequence[tuple[str, int]]) -> dict[str, SkillRef]:
        if not skills or self._workspace is None:
            return {}
        try:
            metas, _ = await SkillResolver(skill_directory(self._settings)).resolve(
                [SkillRefSpec(slug, version) for slug, version in skills]
            )
        except CapabilityUnavailable:
            logger.warning("取不到技能 %s，这次不加载", [s for s, _ in skills], exc_info=True)
            return {}
        # 逐个：一个技能一批文件，对象存储没有跨目录的批量复制；拷不过来的只影响它自己
        placed = await asyncio.gather(*(self._place(meta) for meta in metas))
        return {ref.name: ref for ref in placed if ref is not None}

    async def _place(self, meta: SkillMeta) -> SkillRef | None:
        try:
            [ref] = await seed_session_skills(self._workspace, [meta])
        except Exception:
            logger.warning(
                "技能 %s@v%s 没能放进对话，不加载", meta.slug, meta.version, exc_info=True
            )
            return None
        return ref

    async def body(self, ref: SkillRef) -> str | None:
        if self._workspace is None:
            return None
        read = await self._workspace.aread(ref.path, 0, _BODY_LINES)
        if read.error or read.file_data is None or read.next_offset is not None:
            logger.info("技能 %s 的正文没有直接放进上下文：%s", ref.name, read.error or "太长")
            return None
        return str(read.file_data["content"])
