"""跨副本通知，业务代码用的那一层（c4-model/infra-platform/code-notices.html）。

    登记一条    ORDER_CHANGED = Notice("shop", "order-changed", NoticeKind.INVALIDATE,
                                       NoticeScope.TENANT, "订单", fallback_s=60)
    发          notices.after_commit(session, ORDER_CHANGED, order_uuid)   写库的地方，提交后才发
                await notices.send(ORDER_CHANGED, order_uuid)              不在事务里
    收          notices.on(ORDER_CHANGED, 收到怎么办, catch_up=漏了怎么补)
    等          await notices.wait_for(DECIDED, approval_uuid, 去库里看一眼)

规矩（只当提醒、必有兜底、漏了就当全变了）和断线、积压的处理在 atlas_redis；这一层只加两件事：
    · 发跟着事务走：提交了才发，回滚不发，一个事务里重复的只发一次
    · 按企业的通知：发的时候取当前企业，处理的时候进入那个企业
"""

from atlas_redis import CatchUpReason, Notice, NoticeKind, NoticeScope, Signal, Watch

from .service import Notices

__all__ = [
    "CatchUpReason",
    "Notice",
    "NoticeKind",
    "NoticeScope",
    "Notices",
    "Signal",
    "Watch",
]
