"""登录的人：他是谁、属于哪个企业、在用户中心里能做什么。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from ..catalog.menus import MenuNode
from ..db.models import Credential, Tenant, User
from ..kernel.audit import Actor

__all__ = ["Carrier", "Principal"]


class Carrier(StrEnum):
    """他是怎么带着身份来的。"""

    #: 网关验过访问令牌、写了身份头
    GATEWAY = "GATEWAY"
    #: 手机：Authorization: Bearer
    BEARER = "BEARER"
    #: 浏览器直接带 Cookie 来：写请求要校 CSRF
    COOKIE = "COOKIE"


@dataclass(frozen=True)
class Principal:
    user: User
    credential: Credential
    tenant: Tenant
    #: 在用户中心里的操作码
    operations: frozenset[str]
    #: 在用户中心里看得到的菜单（树）
    menus: list[MenuNode]
    #: 这次登录的会话（刷新令牌那一行）；经网关身份头进来的请求不知道，为空
    session_uuid: UUID | None
    carrier: Carrier

    @property
    def actor(self) -> Actor:
        return Actor.user(self.user.uuid)

    def has(self, op: str) -> bool:
        return op in self.operations
