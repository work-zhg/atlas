"""调用用户中心失败的几种情况，按「该怎么办」分，不按状态码分。"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Any

__all__ = ["Fault", "UserCenterFault", "classify"]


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
