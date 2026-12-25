from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from ..db.models import Thread
from ..providers.filesystem import make_workspace
from ..providers.filesystem.skill_copy import SkillResolver, seed_session_skills
from ..settings import Settings
from ..skills import skill_directory

__all__ = ["SkillSeeder"]

logger = logging.getLogger(__name__)


class SkillSeeder:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def seed(self, thread: Thread, refs: Sequence[Any]) -> None:
        if not refs:
            return
        fs = make_workspace(
            self._settings,
            thread.owner_uuid,
            thread.thread_uuid,
            thread.workspace_dir,
            space=thread.space_prefix,
        )
        if fs is None:
            logger.info("未配置对象存储，跳过技能投送 thread=%s", thread.thread_uuid)
            return
        metas, skipped = await SkillResolver(skill_directory(self._settings)).resolve(
            refs, with_descriptions=False
        )
        await seed_session_skills(fs, metas)
        if skipped:
            logger.warning("会话 %s 跳过了已下架的技能：%s", thread.thread_uuid, skipped)
        logger.info("会话 %s 投送了 %d 个技能", thread.thread_uuid, len(metas))
