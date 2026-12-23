"""值对象 OutletCredential：刚生成的账号密码。

设进 StarRocks、交给读者之后就丢掉，要换就再生成一个。"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from uuid import UUID

from .model import account_name

__all__ = ["OutletCredential"]


@dataclass(frozen=True)
class OutletCredential:
    account: str
    #: ★ 只在内存里：不落库，repr 里也没有
    password: str = field(repr=False)

    @classmethod
    def generate(cls, tenant_uuid: UUID) -> OutletCredential:
        return cls(account_name(tenant_uuid), secrets.token_urlsafe(24))
