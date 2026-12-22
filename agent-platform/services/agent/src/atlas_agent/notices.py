"""Atlas 的跨副本通知目录（用法见 atlas_notices）。加一种通知就在这里登记一条。

只登记 Atlas 自己改的东西。授权在用户中心改、Key 在模型平台改、MCP 权限在 MCP 网关改，Atlas 收不到
通知，靠各自缓存的过期时间（uc.authz_ttl_s、mcp.access_ttl_s）。
"""

from __future__ import annotations

from atlas_notices import Notice, NoticeKind, NoticeScope

__all__ = ["APPROVAL_DECIDED", "SERVICE_MODEL_CHANGED"]

#: 审批有结果了：叫醒在线等着的 CLI 权限请求（cli/permission.py）
APPROVAL_DECIDED = Notice(
    "agent",
    "approval-decided",
    NoticeKind.WAKE,
    NoticeScope.TENANT,
    "审批",
    fallback_s=30.0,
)

#: 系统功能用哪个模型改了（services/service_models.py）：清掉这个企业这一项的缓存
SERVICE_MODEL_CHANGED = Notice(
    "agent",
    "service-model-changed",
    NoticeKind.INVALIDATE,
    NoticeScope.TENANT,
    "用途",
    fallback_s=60.0,
)
