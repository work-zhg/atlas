"""用户中心给的结果和写给它的授权。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any
from uuid import UUID

__all__ = ["Accessible", "AuthzSnapshot", "Grant", "Level"]


class Level(IntEnum):
    """数据权限的级别，按大小比较。"""

    NONE = 0
    READ = 1
    WRITE = 2
    OWNER = 3

    @classmethod
    def of(cls, raw: Any) -> Level:
        """不认识的当作没有权限。"""
        return cls.__members__.get(str(raw or "").upper(), cls.NONE)


@dataclass(frozen=True)
class AuthzSnapshot:
    """一个人在一个企业里能用什么：能不能进本应用、有哪些操作码。"""

    uid: str
    name: str = ""
    account: str = ""
    status: str = "active"
    #: 用户中心给的所属企业：核对请求头里写的那个
    tenant: UUID | None = None
    #: 能不能进本应用。企业停用、到期后也是 False（业务系统不另外看企业的状态）
    can_access: bool = False
    operations: frozenset[str] = frozenset()
    roles: tuple[str, ...] = ()
    menus: tuple[Any, ...] = ()

    @property
    def disabled(self) -> bool:
        return self.status == "disabled"

    @classmethod
    def of(cls, body: Mapping[str, Any]) -> AuthzSnapshot:
        user = body.get("user") or {}
        return cls(
            uid=str(user.get("id") or ""),
            name=str(user.get("name") or ""),
            account=str(user.get("account") or ""),
            status=str(user.get("status") or "active"),
            tenant=_uuid(user.get("tenant_id")),
            can_access=bool(body.get("can_access")),
            operations=frozenset(str(p) for p in body.get("permissions") or ()),
            roles=tuple(str(r) for r in body.get("roles") or ()),
            menus=tuple(body.get("menus") or ()),
        )


@dataclass(frozen=True)
class Accessible:
    """一个人在一个数据编码下能访问什么。"""

    #: 单独授给他的数据 → 级别
    items: Mapping[str, str] = field(default_factory=dict)
    #: 对这个编码下全部数据的级别；够的话 items 不用看
    type_level: str = Level.NONE.name


@dataclass(frozen=True)
class Grant:
    """一条授权：给谁、什么级别。subject_type 是 user 或 dept（大小写都行）。"""

    level: str
    subject_type: str
    subject_id: str
    #: 授给部门时：连下级部门一起
    include_sub: bool = False

    @classmethod
    def user(cls, level: str, uid: str) -> Grant:
        return cls(level, "user", uid)

    def as_json(self) -> dict[str, Any]:
        return {
            "permission": self.level,
            "subject_type": self.subject_type.upper(),
            "subject_id": self.subject_id,
            "include_sub": self.include_sub,
        }


def _uuid(raw: Any) -> UUID | None:
    try:
        return UUID(str(raw)) if raw else None
    except ValueError:
        return None
