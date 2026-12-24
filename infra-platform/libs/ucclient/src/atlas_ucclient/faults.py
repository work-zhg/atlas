"""调用用户中心失败的几种情况，按「该怎么办」分，不按状态码分。"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Any

__all__ = ["FORWARDED_CODES", "Fault", "UserCenterFault", "classify"]


class Fault(StrEnum):
    #: 连不上、5xx、不认本服务这个调用方：等一会儿可能就好，一律不放行
    UNAVAILABLE = "unavailable"
    #: 这个企业没开通本应用：明确的回答，重试没有用
    APP_NOT_ENABLED = "app_not_enabled"
    #: 要这条数据的 Owner 才能改授权
    NOT_OWNER = "not_owner"
    #: 不能去掉最后一个 Owner
    LAST_OWNER = "last_owner"
    #: 没有这个人 / 这条数据 / 这个数据编码；取授权快照时还包括「不在这个租户里」
    NOT_FOUND = "not_found"
    #: 和现有的冲突
    CONFLICT = "conflict"
    #: 请求本身不对
    INVALID = "invalid"


_BY_CODE = {
    "APP_NOT_ENABLED": Fault.APP_NOT_ENABLED,
    "OWNER_REQUIRED": Fault.NOT_OWNER,
    "NOT_DATA_OWNER": Fault.NOT_OWNER,
    "LAST_DATA_OWNER": Fault.LAST_OWNER,
}


#: 各服务把它换成自己的哪种错误、回哪个状态码，由服务定
_ANY = (400, 403, 404, 409, 422)
#: 用户中心的错误码里，服务会原样回给自己的调用方的那些：写进服务的 CATALOG
FORWARDED_CODES: Mapping[str, tuple[tuple[int, ...], str]] = {
    "APP_NOT_ENABLED": (_ANY, "这个企业没有开通本应用"),
    "DATA_ACL_NOT_FOUND": (_ANY, "数据授权不存在"),
    "DATA_NOT_FOUND": (_ANY, "数据不存在"),
    "DATA_TYPE_NOT_FOUND": (_ANY, "数据编码不存在"),
    "DIGITAL_EMPLOYEE_NOT_FOUND": (_ANY, "数字员工不存在"),
    "DIGITAL_NOT_ALLOWED": (_ANY, "数字员工不能这样用"),
    "LAST_DATA_OWNER": (_ANY, "至少保留一名可用的 Owner"),
    "LEVEL_INVALID": (_ANY, "权限级别只能是 READ、WRITE、OWNER"),
    "NOT_DATA_OWNER": (_ANY, "只有 Owner 可以修改这条数据的授权"),
    "NOT_SOURCE_APP": (_ANY, "只有创建它的应用可以修改这个数字员工"),
    "OWNER_DISABLED": (_ANY, "负责人已停用"),
    "OWNER_NOT_FOUND": (_ANY, "负责人不存在"),
    "OWNER_NOT_HUMAN": (_ANY, "负责人必须是人"),
    "OWNER_OUT_OF_SCOPE": (_ANY, "负责人不在本应用的可访问范围内"),
    "OWNER_REQUIRED": (_ANY, "改已有授权要由 Owner 来改；第一次授权里要有一条 OWNER"),
    "SUBJECT_NOT_FOUND": (_ANY, "授权的对象（用户或部门）不存在"),
    "USER_DISABLED": (_ANY, "用户已停用"),
    "USER_NOT_FOUND": (_ANY, "用户不存在"),
}


class UserCenterFault(Exception):
    """一次调用失败。code、message、details 是用户中心的原话；连不上时 status 为 None。"""

    def __init__(
        self,
        kind: Fault,
        message: str,
        *,
        code: str = "",
        status: int | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.code = code
        self.status = status
        self.details = dict(details or {})


def classify(status: int, code: str) -> Fault:
    """先看错误码，再看状态码。

    ★ 没见过的 401、403 = 用户中心不认本服务这个调用方，不能当成「这个人没权限」放过去。
    """
    if (known := _BY_CODE.get(code)) is not None:
        return known
    if status == 404:
        return Fault.NOT_FOUND
    if status == 409:
        return Fault.CONFLICT
    if status >= 500 or status in (401, 403):
        return Fault.UNAVAILABLE
    return Fault.INVALID
