"""调开放接口的应用：是哪个应用、替哪个企业、企业现在能不能用。"""

from __future__ import annotations

from dataclasses import dataclass

from ..db.models import App, Tenant
from ..kernel.audit import Actor

__all__ = ["AppCaller"]


@dataclass(frozen=True)
class AppCaller:
    app: App
    tenant: Tenant
    #: 请求头 X-Uid（谁在用）：只记进审计，不拿来判权
    on_behalf: str | None = None
    #: 企业已停用或已到期：只有只读的权限查询会走到这一步，结果一律是「无权限」
    blocked: bool = False

    def actor(self) -> Actor:
        return Actor.app(self.app.uuid, self.on_behalf)
