"""调用户中心的客户端：授权快照（auth.py）、模型的授权（perms.py）共用一个。

错误只有一套口径：
    不可达、5xx、意外的 401 / 403       Unavailable（503）—— 一律不放行
    这个企业没开通、不是 Owner           Forbidden；去掉最后一个 Owner → Conflict
    没有这个人 / 这条数据                NotFound
    其他                                Invalid
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

import httpx
from atlas_ucclient import Fault, UserCenterClient, UserCenterFault

from .errors import Conflict, Forbidden, Invalid, NotFound, Unavailable
from .settings import GatewaySettings

__all__ = ["user_center"]

_ERRORS = {
    Fault.APP_NOT_ENABLED: Forbidden,
    Fault.NOT_OWNER: Forbidden,
    Fault.LAST_OWNER: Conflict,
    Fault.NOT_FOUND: NotFound,
}


def _error(fault: UserCenterFault) -> Exception:
    if fault.kind is Fault.UNAVAILABLE:
        return Unavailable("用户中心暂不可用，暂时无法校验模型的授权", code="AUTHZ_UNAVAILABLE")
    return _ERRORS.get(fault.kind, Invalid)(fault.message, code=fault.code or None)


def user_center(
    settings: GatewaySettings,
    identity: Callable[[], Mapping[str, str]],
    transport: httpx.AsyncBaseTransport | None = None,
) -> UserCenterClient:
    return UserCenterClient(
        lambda: settings.uc_base_url,
        app_name="模型平台",
        identity=identity,
        to_error=_error,
        transport=transport,
    )
