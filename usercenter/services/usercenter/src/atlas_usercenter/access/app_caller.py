from __future__ import annotations

from dataclasses import dataclass

from ..db.models import App, Tenant
from ..kernel.audit import Actor

__all__ = ["AppCaller"]


@dataclass(frozen=True)
class AppCaller:
    app: App
    tenant: Tenant
    on_behalf: str | None = None
    blocked: bool = False

    def actor(self) -> Actor:
        return Actor.app(self.app.uuid, self.on_behalf)
