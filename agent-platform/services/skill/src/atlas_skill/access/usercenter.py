from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from uuid import UUID

import httpx
from atlas_ucclient import AuthzSnapshot, Fault, Snapshots, UserCenterClient, UserCenterFault

from ..errors import Forbidden, Unauthorized, Unavailable
from ..i18n import t

__all__ = ["UserCenterGateway"]

logger = logging.getLogger(__name__)


def _error(fault: UserCenterFault) -> Exception:
    match fault.kind:
        case Fault.NOT_FOUND:
            return Unauthorized(t("common.signInFirst"))
        case Fault.APP_NOT_ENABLED:
            return Forbidden(fault.message)
    return Unavailable(t("access.cannotCheck"))


class UserCenterGateway:
    def __init__(
        self,
        base_url: str,
        *,
        app_code: str = "skill",
        snapshot_ttl_s: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = UserCenterClient(
            base_url, app_name=t("app.name"), to_error=_error, timeout=5.0, transport=transport
        )
        self._app_code = app_code
        self._snapshots = Snapshots(snapshot_ttl_s)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def names(self, uids: Collection[str], identity: Mapping[str, str]) -> dict[str, str]:
        client = self._client.acting({**identity, "X-Caller-App": self._app_code})
        try:
            found = await client.users(uids)
        except (Forbidden, Unauthorized, Unavailable) as exc:
            logger.warning("取不到用户的名字，页面先不显示：%s", exc)
            return {}
        return {uid: u["name"] or u["account"] for uid, u in found.items()}

    async def authz(
        self, auth_uid: str, tenant: UUID, identity: Mapping[str, str]
    ) -> AuthzSnapshot:
        client = self._client.acting({**identity, "X-Caller-App": self._app_code})
        snap = await self._snapshots.of(client, auth_uid, tenant)
        if snap.disabled:
            raise Unauthorized(t("common.accountDisabled"))
        if not snap.can_access:
            raise Forbidden(t("access.notAllowed"))
        return snap
