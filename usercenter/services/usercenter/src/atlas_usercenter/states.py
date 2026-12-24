"""用户中心里各种状态、类型的取值（Demo 式代码排查 2026-12-17 #8）。

★ 只在这里定义一次：库里的 CHECK 约束、服务里的判断都从这些枚举来，拼错一个值会直接报错，不会让
  判断「永远不成立」。StrEnum 和字符串比较相等，库里读出来的值不用转换。
★ 接口上的取值（开放接口的 USER / DEPT、列表筛选的 all）是对外契约，写在各自的 schema 里，
  不在这里。
"""

from __future__ import annotations

from enum import StrEnum

__all__ = [
    "AclSource",
    "ActorType",
    "CatalogSource",
    "GrantKind",
    "ManagerSource",
    "MenuType",
    "PersonStatus",
    "Status",
    "SubjectType",
    "TenantStatus",
    "UserType",
    "check_in",
]


class TenantStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    CLOSED = "closed"


class Status(StrEnum):
    """人、应用、企业开通的应用：启用 / 停用。"""

    ACTIVE = "active"
    DISABLED = "disabled"


class PersonStatus(StrEnum):
    """页面上显示的人的状态：由启停、登录锁定、激活推出来的，不存库（见 common.person_status）。"""

    ACTIVE = "active"
    #: 还没登录过
    PENDING = "pending"
    LOCKED = "locked"
    DISABLED = "disabled"


class UserType(StrEnum):
    HUMAN = "human"
    #: 数字员工：没有部门，挂在所有者和来源应用下
    DIGITAL = "digital"


class ManagerSource(StrEnum):
    """直属上级是怎么定的：本部门负责人，或往上找到的第一个上级部门负责人。"""

    OWN_DEPT = "own_dept"
    ANCESTOR = "ancestor"


class MenuType(StrEnum):
    DIR = "dir"
    MENU = "menu"


class GrantKind(StrEnum):
    """角色授权授的是什么：岗位（带着它的角色）或角色。"""

    POSITION = "position"
    ROLE = "role"


class SubjectType(StrEnum):
    """授给谁：人或部门（部门可以含下级）。"""

    USER = "user"
    DEPT = "dept"


class AclSource(StrEnum):
    """一条数据权限是怎么来的：人在页面上加的，或接入应用经开放接口加的。"""

    MANUAL = "manual"
    API = "api"


class CatalogSource(StrEnum):
    """操作码、菜单是怎么来的：手工加的，或应用内置、随代码同步的。"""

    MANUAL = "manual"
    BUILTIN = "builtin"


class ActorType(StrEnum):
    """审计里谁做的：人、接入应用、系统自己、运营中心。"""

    USER = "user"
    APP = "app"
    SYSTEM = "system"
    OPS = "ops"


def check_in(column: str, values: type[StrEnum]) -> str:
    """CHECK 约束的表达式：status IN ('a','b',…)，从枚举生成。"""
    return f"{column} IN ({','.join(repr(v.value) for v in values)})"
