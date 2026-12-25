from __future__ import annotations

import httpx
from atlas_ucclient import Fault, UserCenterClient, UserCenterFault

from ..errors import Conflict, Forbidden, Invalid, NotFound, Unavailable
from ..settings import MemorySettings
from .identity import outbound_headers

__all__ = ["user_center"]

_ERRORS = {
    Fault.APP_NOT_ENABLED: Forbidden,
    Fault.NOT_OWNER: Forbidden,
    Fault.LAST_OWNER: Conflict,
    Fault.NOT_FOUND: NotFound,
}


def _error(fault: UserCenterFault) -> Exception:
    if fault.kind is Fault.UNAVAILABLE:
        return Unavailable("用户中心暂不可用，暂时无法校验权限")
    return _ERRORS.get(fault.kind, Invalid)(fault.message, code=fault.code or None)


def user_center(
    settings: MemorySettings, transport: httpx.AsyncBaseTransport | None = None
) -> UserCenterClient:
    return UserCenterClient(
        lambda: settings.uc_base_url,
        app_name="Agent 平台",
        identity=outbound_headers,
        to_error=_error,
        transport=transport,
    )
