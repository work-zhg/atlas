"""身份与权限领域：这个人是谁、对这个实例有什么级别、能不能替某个主体操作。全部以用户中心为准，不建表。

不依赖别的领域；账号领域读成员目录，入口用 AccessControl、SubjectGuard。
"""

from .actor import Actor, AuthSnapshot, Via
from .control import AccessControl, Basis, SubjectGuard
from .directory import Member, MemberDirectory, MemberKind
from .levels import LEVEL_TEXT, InstanceLevel
from .usercenter import UserCenterGateway

__all__ = [
    "LEVEL_TEXT",
    "AccessControl",
    "Actor",
    "AuthSnapshot",
    "Basis",
    "InstanceLevel",
    "Member",
    "MemberDirectory",
    "MemberKind",
    "SubjectGuard",
    "UserCenterGateway",
    "Via",
]
