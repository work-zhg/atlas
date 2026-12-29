from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

__all__ = ["AdminSpec", "TenantSpec"]


@dataclass(frozen=True)
class AdminSpec:
    account: str
    name: str
    email: str | None = None
    password: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class TenantSpec:
    uuid: UUID
    code: str
    name: str
    admin: AdminSpec
    max_users: int | None = None
    expires_at: datetime | None = None
    blocked_apps: tuple[str, ...] = ()
