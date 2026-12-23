"""要开一个什么样的企业。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

__all__ = ["AdminSpec", "TenantSpec"]


@dataclass(frozen=True)
class AdminSpec:
    """首个管理员。"""

    account: str
    name: str
    email: str | None = None
    #: 自助注册时他自己设的：用它，不生成临时密码，登录不要求改密。不进审计、不写日志
    password: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class TenantSpec:
    #: 调用方先生成：重做时用同一个，不会建出两个
    uuid: UUID
    code: str
    name: str
    admin: AdminSpec
    max_users: int | None = None
    expires_at: datetime | None = None
    #: 要开通的应用（编码）
    apps: tuple[str, ...] = ()
