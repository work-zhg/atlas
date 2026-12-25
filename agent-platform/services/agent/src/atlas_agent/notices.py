from __future__ import annotations

from atlas_notices import Notice, NoticeKind, NoticeScope

__all__ = ["APPROVAL_DECIDED", "SERVICE_MODEL_CHANGED"]

APPROVAL_DECIDED = Notice(
    "agent",
    "approval-decided",
    NoticeKind.WAKE,
    NoticeScope.TENANT,
    "审批",
    fallback_s=30.0,
)

SERVICE_MODEL_CHANGED = Notice(
    "agent",
    "service-model-changed",
    NoticeKind.INVALIDATE,
    NoticeScope.TENANT,
    "用途",
    fallback_s=60.0,
)
