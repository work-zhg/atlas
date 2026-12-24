"""用户中心给的结果和写给它的授权。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, NotRequired, TypedDict
from uuid import UUID

__all__ = [
    "Accessible",
    "AuthzSnapshot",
    "DeptInfo",
    "DigitalEmployeeInfo",
    "Grant",
    "GrantInfo",
    "GrantSource",
    "GrantSubject",
    "HolderInfo",
    "HolderUser",
    "Level",
    "ManagerInfo",
    "TenantInfo",
    "UserDept",
    "UserDetail",
    "UserInfo",
]

# 下面这些 TypedDict 和用户中心开放接口的返回一字不差，由用户中心的 test_client_contract.py 核对


class UserInfo(TypedDict):
    """一个人（含数字员工）的基本资料。"""

    id: str
    #: human | digital
    user_type: str
    account: str
    name: str
    email: str | None
    #: active | disabled
    status: str
    #: 数字员工不进组织树，没有部门
    dept_id: str | None
    #: 数字员工的负责人
    owner_id: str | None


class UserDept(TypedDict):
    id: str
    #: 「一级部门 / 二级部门」，不含根部门
    path: str


class ManagerInfo(TypedDict):
    id: str
    name: str
    account: str
    #: own_dept = 本部门负责人；ancestor = 上级部门负责人
    source: str | None


class UserDetail(TypedDict):
    """单个人的资料：比基本资料多部门路径、直属上级、来源应用。"""

    id: str
    tenant_id: str
    user_type: str
    account: str
    name: str
    email: str | None
    status: str
    dept: UserDept | None
    owner_id: str | None
    #: 数字员工是哪个应用建的，和它在那边的编号
    source_app: str | None
    external_ref: str | None
    manager: ManagerInfo | None


class DeptInfo(TypedDict):
    id: str
    parent_id: str | None
    name: str
    leader_id: str | None


class TenantInfo(TypedDict):
    id: str
    code: str
    name: str
    status: str
    #: 系统租户（运营团队所在的）
    is_system: bool


class DigitalEmployeeInfo(TypedDict):
    id: str
    user_type: str
    account: str
    name: str
    description: str | None
    owner_id: str | None
    source_app: str | None
    external_ref: str | None
    status: str


class GrantSource(TypedDict):
    """有效级别从哪来。scope：data = 授给这条数据；data_type = 授给它所属编码下的全部数据。"""

    #: USER | DEPT
    type: str
    level: str
    scope: str
    #: 下面两项只有部门才有
    dept: NotRequired[str | None]
    include_sub: NotRequired[bool]


class HolderUser(TypedDict):
    id: str
    account: str
    name: str


class HolderInfo(TypedDict):
    """实际有权限的一个人（部门授权已经展开到人）。"""

    user: HolderUser
    permission: str
    sources: list[GrantSource]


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


class GrantSubject(TypedDict):
    """授给谁：人（含数字员工）或部门。"""

    type: str
    id: str
    name: str
    #: 下面三项只有人才有；user_type 区分数字员工
    account: NotRequired[str]
    status: NotRequired[str]
    user_type: NotRequired[str]


class GrantInfo(TypedDict):
    """一条数据上已有的一条授权。"""

    id: str
    permission: str
    subject: GrantSubject
    #: 授给部门时含不含下级部门
    include_sub: bool
    #: api = 业务系统写的；manual = 在用户中心管理台授的
    source: str
    granted_at: str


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
