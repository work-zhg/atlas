from __future__ import annotations

from collections.abc import Callable, Mapping

import httpx
from atlas_ucclient import Fault, UserCenterClient, UserCenterFault

from .errors import Conflict, Forbidden, Invalid, NotFound, Unavailable
from .i18n import t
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
        return Unavailable(t("grant.ucUnavailable"), code="AUTHZ_UNAVAILABLE")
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
