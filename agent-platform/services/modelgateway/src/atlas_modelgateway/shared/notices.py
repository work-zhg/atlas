from __future__ import annotations

from atlas_notices import Notice, NoticeKind, NoticeScope

__all__ = ["CONFIG_CHANGED", "KEYS_CHANGED"]

CONFIG_CHANGED = Notice(
    "modelgw",
    "config-changed",
    NoticeKind.INVALIDATE,
    NoticeScope.PLATFORM,
    "企业",
    fallback_s=30.0,
)

KEYS_CHANGED = Notice(
    "modelgw",
    "keys-changed",
    NoticeKind.INVALIDATE,
    NoticeScope.PLATFORM,
    "Key 摘要",
    fallback_s=30.0,
)
