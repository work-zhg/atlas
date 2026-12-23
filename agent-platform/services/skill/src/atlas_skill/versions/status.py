"""VersionStatus：一个技能版本的状态（c4-model/skill/code-versions.html）。

★ 没有草稿、扫描中：检查是同步做完的（≤ 20MB 的正则扫描，毫秒级），多一个中间态只会多一种
  「进程重启后卡在半路」的情况。
"""

from __future__ import annotations

from enum import StrEnum

__all__ = ["VersionStatus"]


class VersionStatus(StrEnum):
    PENDING_REVIEW = "pending_review"  # 等人工审查
    REJECTED = "rejected"  # 草稿已删，行留作记录
    PUBLISHED = "published"
    DISABLED = "disabled"  # 不能被新引用，已有的照常
    REVOKED = "revoked"  # 装配时跳过，不可撤销

    @classmethod
    def runtime_visible(cls) -> tuple[VersionStatus, ...]:
        """运行时看得见的。待审查、被拒的结构性地拿不到。"""
        return (cls.PUBLISHED, cls.DISABLED, cls.REVOKED)
