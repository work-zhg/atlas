from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

import httpx
from atlas_ucclient import (
    AuthzSnapshot,
    DeptInfo,
    Fault,
    Grant,
    GrantInfo,
    HolderInfo,
    TenantInfo,
    UserCenterClient,
    UserCenterFault,
    UserInfo,
)

from .errors import Conflict, Forbidden, Invalid, NotFound, Upstream
from .i18n import t
from .outbound import outbound_headers

__all__ = ["MARKET_CODE", "TEAM_CODE", "UserCenter"]

TEAM_CODE = "Team"
MARKET_CODE = "FlowMarket"

_ERRORS = {
    Fault.APP_NOT_ENABLED: Forbidden,
    Fault.NOT_OWNER: Forbidden,
    Fault.CONFLICT: Conflict,
    Fault.NOT_FOUND: NotFound,
}


def _error(fault: UserCenterFault) -> Exception:
    if fault.kind is Fault.UNAVAILABLE:
        return Upstream("UC_UNAVAILABLE", fault.message)
    if fault.kind is Fault.LAST_OWNER:
        return Conflict(fault.code or "LAST_OWNER", t("team.lastOwner"))
    return _ERRORS.get(fault.kind, Invalid)(
        fault.code or "UC_ERROR", fault.message, **fault.details
    )


class UserCenter:
    def __init__(self, base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._client = UserCenterClient(
            base_url,
            app_name="AI TeamFlow",
            identity=outbound_headers,
            to_error=_error,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def authz(self, uid: UUID) -> AuthzSnapshot:
        return await self._client.authz(uid)

    async def users_by_id(self, uids: Sequence[UUID]) -> list[UserInfo]:
        return list((await self._client.users([str(u) for u in uids])).values())

    async def search_users(self, q: str | None, *, size: int = 20) -> list[UserInfo]:
        return await self._client.search_users(q, size=size)

    async def depts(self) -> list[DeptInfo]:
        return await self._client.depts()

    async def tenants(self) -> list[TenantInfo]:
        return await self._client.tenants()

    async def data_level(self, code: str, data_id: UUID, uid: UUID) -> str:
        return (await self._client.levels(code, [str(data_id)], uid))[str(data_id)]

    async def type_levels(self, codes: Sequence[str], uid: UUID) -> dict[str, str]:
        return await self._client.type_levels(codes, uid)

    async def accessible(self, code: str, uid: UUID, min_level: str = "READ") -> dict[str, str]:
        return dict((await self._client.accessible_by(code, uid, min_level=min_level)).items)

    async def write_grants(
        self, code: str, data_id: UUID, data_name: str, grants: list[Grant], operator: UUID | None
    ) -> None:
        key = str(data_id)
        await self._client.write(code, {key: grants}, names={key: data_name}, operator=operator)

    async def acl(self, code: str, data_id: UUID) -> list[GrantInfo]:
        return (await self._client.acl(code, [str(data_id)]))[str(data_id)]

    async def holders(self, code: str, data_id: UUID, min_level: str = "READ") -> list[HolderInfo]:
        return await self._client.holders(code, str(data_id), min_level=min_level)

    async def rosters(self, code: str, data_ids: Sequence[UUID]) -> dict[str, dict[str, str]]:
        return await self._client.rosters(code, [str(i) for i in data_ids])

    async def update_grant(self, acl_id: str, operator: UUID, *, permission: str) -> None:
        await self._client.update_grant(acl_id, operator, level=permission)

    async def delete_grant(self, acl_id: str, operator: UUID) -> None:
        await self._client.revoke(acl_id, operator)

    async def delete_data(self, code: str, data_id: UUID) -> None:
        await self._client.drop(code, [str(data_id)])

    async def rename_data(self, code: str, data_id: UUID, name: str) -> None:
        await self._client.rename(code, str(data_id), name)
