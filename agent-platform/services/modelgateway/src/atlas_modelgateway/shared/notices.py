"""模型网关的跨副本通知目录（用法见 atlas_notices）：管理平台改完配置，叫各网关副本马上换新的。

★ 两种都是平台级：一次改动可能涉及几个企业（市场模型），编号里带企业就行，不用一个企业发一条。
★ 兜底是配置版本号（shared/sync.py）：网关每秒看一次；Redis 整个不可用时按 30 秒重新加载。
"""

from __future__ import annotations

from atlas_notices import Notice, NoticeKind, NoticeScope

__all__ = ["CONFIG_CHANGED", "KEYS_CHANGED"]

#: 账号、模型、线路改了。不带编号 = 所有企业（改了平台级的参数写法）
CONFIG_CHANGED = Notice(
    "modelgw",
    "config-changed",
    NoticeKind.INVALIDATE,
    NoticeScope.PLATFORM,
    "企业",
    fallback_s=30.0,
)

#: Key 停用、删除、重置、改了能用的模型。带的是 Key 的摘要（不是 Key 本身）
KEYS_CHANGED = Notice(
    "modelgw",
    "keys-changed",
    NoticeKind.INVALIDATE,
    NoticeScope.PLATFORM,
    "Key 摘要",
    fallback_s=30.0,
)
