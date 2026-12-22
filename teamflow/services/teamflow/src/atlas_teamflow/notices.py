"""TeamFlow 的跨副本通知目录（用法见 atlas_notices）。加一种通知就在这里登记一条。

都只是提醒：库是唯一事实，收到以后去库里（或用户中心）取。
"""

from __future__ import annotations

from atlas_notices import Notice, NoticeKind, NoticeScope

__all__ = ["NODE_PENDING", "PROCESS_CHANGED", "TEAM_CHANGED"]

#: 流程有新事件落库了：叫醒开着这条流程页面的实时推送，按游标去库里取（api/flow.py）
PROCESS_CHANGED = Notice(
    "teamflow",
    "process-changed",
    NoticeKind.WAKE,
    NoticeScope.TENANT,
    "流程",
    fallback_s=15.0,
)

#: 节点有指令要投、有 run 要取消：各副本去抢节点会话行，锁到的投（collab/dispatcher.py）。
#: 兜底是投递扫描（系统参数 dispatch.sweep_interval_s，默认 15 秒）
NODE_PENDING = Notice(
    "teamflow",
    "node-pending",
    NoticeKind.WAKE,
    NoticeScope.TENANT,
    "节点",
    fallback_s=15.0,
)

#: 团队的成员或级别变了：作废这个团队的级别缓存（access/control.py）。
#: 兜底是缓存的过期时间（系统参数 uc.authz_ttl_s，默认 30 秒）
TEAM_CHANGED = Notice(
    "teamflow",
    "team-changed",
    NoticeKind.INVALIDATE,
    NoticeScope.TENANT,
    "团队",
    fallback_s=30.0,
)
