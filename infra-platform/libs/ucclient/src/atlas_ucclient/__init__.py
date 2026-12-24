"""用户中心开放接口（/open/v1）的客户端（c4-model/infra-platform/code-ucclient.html）。

    UserCenterClient   全部接口：授权快照、人和部门、数字员工、数据权限。要几个就一次问几个
    UserCenterFault    调用失败，按「该怎么办」分成几种（Fault）；各服务给一个函数换成自己的错误类型
    Snapshots          授权快照的短时缓存
    BatchCache         按键短时缓存一批结果，同时要同一个键的只问一次

各服务自己的那一层（防腐层）只留两件事：用哪个数据编码、把结果换成自己的领域对象。
"""

from .cache import BatchCache
from .client import UserCenterClient, identity_headers
from .faults import FORWARDED_CODES, Fault, UserCenterFault
from .models import (
    Accessible,
    AuthzSnapshot,
    DeptInfo,
    DigitalEmployeeInfo,
    Grant,
    GrantInfo,
    GrantLevel,
    GrantOrigin,
    GrantScope,
    GrantSource,
    GrantSubject,
    HolderInfo,
    HolderUser,
    Level,
    LevelName,
    ManagerInfo,
    ManagerSource,
    SubjectType,
    TenantInfo,
    TenantStatus,
    UserDept,
    UserDetail,
    UserInfo,
    UserStatus,
    UserType,
)
from .snapshots import Snapshots

__all__ = [
    "FORWARDED_CODES",
    "Accessible",
    "AuthzSnapshot",
    "BatchCache",
    "DeptInfo",
    "DigitalEmployeeInfo",
    "Fault",
    "Grant",
    "GrantInfo",
    "GrantLevel",
    "GrantOrigin",
    "GrantScope",
    "GrantSource",
    "GrantSubject",
    "HolderInfo",
    "HolderUser",
    "Level",
    "LevelName",
    "ManagerInfo",
    "ManagerSource",
    "Snapshots",
    "SubjectType",
    "TenantInfo",
    "TenantStatus",
    "UserCenterClient",
    "UserCenterFault",
    "UserDept",
    "UserDetail",
    "UserInfo",
    "UserStatus",
    "UserType",
    "identity_headers",
]
