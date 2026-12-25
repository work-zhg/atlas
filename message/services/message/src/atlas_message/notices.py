from __future__ import annotations

from atlas_notices import Notice, NoticeKind, NoticeScope

__all__ = ["BOTS_CHANGED", "WORK_READY"]

BOTS_CHANGED = Notice(
    "message", "bots-changed", NoticeKind.WAKE, NoticeScope.PLATFORM, "机器人", fallback_s=5.0
)

WORK_READY = Notice(
    "message", "work-ready", NoticeKind.WAKE, NoticeScope.PLATFORM, "有活了", fallback_s=2.0
)
