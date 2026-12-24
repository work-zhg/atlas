"""SkillSeeder：把引用的技能按钉死的版本拷进文件主体的技能目录 {主体}/skills/{slug}/{版本}
（c4-model/agent/conversation/code-conversation-thread.html）。

★ 主智能体、子智能体的技能在建会话时投送，不拖到第一轮：用户对「新建会话」的延迟容忍度更高。
  浏览器技能不在智能体配的技能里（随开关带上），每轮开始时确认一次，拷过的不再拷。
"""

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
        """refs：engine 的技能引用（slug、version）。

        ★ 失败不吞。少拷几个文件就默默开始的话，表现是模型「照技能说的做了但脚本不存在」——
          比明确报错难查得多。建会话时异常让整个请求事务回滚，会话根本不会建出来。
        没配对象存储时不投送 —— 那是「没有文件能力」这个产品决定的一部分。
        """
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
        # ★ 拷贝只需要 (slug, version)；描述在每轮装配时取（那里才渲染给模型）。
        #   这里只过滤已下架的 —— 不该因为拉描述而多一次失败点。
        metas, skipped = await SkillResolver(skill_directory(self._settings)).resolve(
            refs, with_descriptions=False
        )
        await seed_session_skills(fs, metas)
        if skipped:
            logger.warning("会话 %s 跳过了已下架的技能：%s", thread.thread_uuid, skipped)
        logger.info("会话 %s 投送了 %d 个技能", thread.thread_uuid, len(metas))
