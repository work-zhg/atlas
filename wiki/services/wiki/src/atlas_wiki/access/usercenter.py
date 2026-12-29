from __future__ import annotations

from collections.abc import Collection, Sequence
from uuid import UUID

import httpx
from atlas_tenancy import TenantScope
from atlas_ucclient import (
    DeptInfo,
    Fault,
    Grant,
    GrantInfo,
    Level,
    UserCenterClient,
    UserCenterFault,
    UserInfo,
    identity_headers,
)

from ..errors import Conflict, Forbidden, Invalid, NotFound, Unavailable
from ..i18n import t
from .rules import VisibleProjects

__all__ = ["UserCenterGateway"]


def _error(fault: UserCenterFault) -> Exception:
    match fault.kind:
        case Fault.LAST_OWNER:
            return Conflict("LAST_OWNER", t("member.ownerRequired"))
        case Fault.NOT_OWNER:
            return Forbidden("OWNER_ONLY", t("access.ownerOnly"))
        case Fault.UNAVAILABLE:
            return Unavailable("UC_UNAVAILABLE", fault.message)
        case Fault.APP_NOT_ENABLED:
            return Forbidden(fault.code, fault.message)
        case Fault.NOT_FOUND:
            return NotFound("UC_NOT_FOUND", fault.message)
    return Invalid("UC_REJECTED", fault.message, uc_code=fault.code)


class UserCenterGateway:
    def __init__(
        self,
        base_url: str,
        *,
        app_code: str,
        data_code: str,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._app_code = app_code
        self._data_code = data_code
        self._client = UserCenterClient(
            base_url, app_name="Wiki", to_error=_error, timeout=timeout, transport=transport
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    def _as(self, uid: str | None = None) -> UserCenterClient:
        return self._client.acting(identity_headers(self._app_code, TenantScope.require(), uid))

    def acting(self, uid: str, tenant: UUID) -> UserCenterClient:
        return self._client.acting(identity_headers(self._app_code, tenant, uid))

    async def level(self, project: UUID, uid: str) -> Level:
        found = await self._as(uid).levels(self._data_code, [str(project)], uid)
        return Level.of(found[str(project)])

    async def accessible(self, uid: str) -> VisibleProjects:
        found = await self._as(uid).accessible_by(self._data_code, uid)
        return VisibleProjects(
            {UUID(i): Level.of(level) for i, level in found.items.items()},
            Level.of(found.type_level),
        )

    async def register(self, project: UUID, name: str, owner: str) -> None:
        client = self._as(owner)
        known = await client.acl(self._data_code, [str(project)])
        if not known[str(project)]:
            await client.register(self._data_code, str(project), name, owner)

    async def rename(self, project: UUID, name: str) -> None:
        await self._as().rename(self._data_code, str(project), name)

    async def drop(self, project: UUID) -> None:
        await self._as().drop(self._data_code, [str(project)])

    async def grants(self, project: UUID) -> list[GrantInfo]:
        return (await self._as().acl(self._data_code, [str(project)]))[str(project)]

    async def write_grants(self, project: UUID, grants: Sequence[Grant], *, operator: str) -> None:
        await self._as(operator).write(self._data_code, {str(project): grants}, operator=operator)

    async def change_grant(self, grant_id: str, level: Level, *, operator: str) -> None:
        await self._as(operator).update_grant(grant_id, operator, level=level.code)

    async def revoke(self, grant_id: str, *, operator: str) -> None:
        await self._as(operator).revoke(grant_id, operator)

    async def rosters(self, projects: Collection[UUID]) -> dict[UUID, dict[UUID, Level]]:
        found = await self._as().rosters(self._data_code, [str(p) for p in projects])
        return {
            UUID(project): {UUID(uid): Level.of(level) for uid, level in people.items()}
            for project, people in found.items()
        }

    async def users(self, uids: Collection[str]) -> dict[str, UserInfo]:
        return await self._as().users(uids)

    async def search_users(self, q: str) -> list[UserInfo]:
        return await self._as().search_users(q, types="human,digital")

    async def depts(self) -> list[DeptInfo]:
        return await self._as().depts()
