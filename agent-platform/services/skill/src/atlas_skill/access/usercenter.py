from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

import httpx
from atlas_ucclient import AuthzSnapshot, Fault, Snapshots, UserCenterClient, UserCenterFault

from ..errors import Forbidden, Unauthorized, Unavailable

__all__ = ["UserCenterGateway"]


def _error(fault: UserCenterFault) -> Exception:
    match fault.kind:
        case Fault.NOT_FOUND:
            return Unauthorized("请先登录")
        case Fault.APP_NOT_ENABLED:
            return Forbidden(fault.message)
    return Unavailable("暂时无法校验权限，请稍后重试")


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
            base_url, app_name="技能", to_error=_error, timeout=5.0, transport=transport
        )
        self._app_code = app_code
        self._snapshots = Snapshots(snapshot_ttl_s)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def authz(
        self, auth_uid: str, tenant: UUID, identity: Mapping[str, str]
    ) -> AuthzSnapshot:
        client = self._client.acting({**identity, "X-Caller-App": self._app_code})
        snap = await self._snapshots.of(client, auth_uid, tenant)
        if snap.disabled:
            raise Unauthorized("账号已停用")
        if not snap.can_access:
            raise Forbidden("没有使用「技能」应用的权限")
        return snap
