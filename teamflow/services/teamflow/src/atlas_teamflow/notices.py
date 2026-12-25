from __future__ import annotations

from atlas_notices import Notice, NoticeKind, NoticeScope

__all__ = ["NODE_PENDING", "PROCESS_CHANGED", "TEAM_CHANGED"]

PROCESS_CHANGED = Notice(
    "teamflow",
    "process-changed",
    NoticeKind.WAKE,
    NoticeScope.TENANT,
    "流程",
    fallback_s=15.0,
)

NODE_PENDING = Notice(
    "teamflow",
    "node-pending",
    NoticeKind.WAKE,
    NoticeScope.TENANT,
    "节点",
    fallback_s=15.0,
)

TEAM_CHANGED = Notice(
    "teamflow",
    "team-changed",
    NoticeKind.INVALIDATE,
    NoticeScope.TENANT,
    "团队",
    fallback_s=30.0,
)
