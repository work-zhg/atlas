from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any
from uuid import UUID

import httpx
from atlas_ucclient import (
    AuthzSnapshot,
    DeptInfo,
    DigitalEmployeeInfo,
    Fault,
    Grant,
    GrantInfo,
    UserCenterClient,
    UserCenterFault,
    UserDetail,
    UserInfo,
)

from ..errors import AppError
from ..outbound import outbound_headers
from ..settings import Settings

__all__ = ["UCClient", "UCError"]


class UCError(AppError):
    status_code = 502

    def __init__(self, code: str, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


_STATUS = {
    Fault.UNAVAILABLE: 503,
    Fault.APP_NOT_ENABLED: 403,
    Fault.NOT_OWNER: 403,
    Fault.NOT_FOUND: 404,
    Fault.LAST_OWNER: 409,
    Fault.CONFLICT: 409,
    Fault.INVALID: 422,
}


def _error(fault: UserCenterFault) -> Exception:
    code = "UC_UNAVAILABLE" if fault.kind is Fault.UNAVAILABLE else fault.code or "UC_ERROR"
    return UCError(code, fault.message, _STATUS[fault.kind])


class UCClient:
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.settings = settings
        self._client = UserCenterClient(
            settings.uc_base_url,
            app_name="Agent 平台",
            identity=outbound_headers,
            to_error=_error,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def authz(self, user_id: UUID) -> AuthzSnapshot:
        return await self._client.authz(user_id)

    async def data_type_levels(self, user_id: UUID, data_codes: Sequence[str]) -> dict[str, str]:
        return await self._client.type_levels(data_codes, user_id)

    async def user(self, user_id: UUID) -> UserDetail | None:
        return await self._client.user(user_id)

    async def search_users(
        self, q: str | None, *, size: int = 20, digital: bool = False
    ) -> list[UserInfo]:
        types = "human,digital" if digital else "human"
        return await self._client.search_users(q, size=size, types=types)

    async def depts_tree(self) -> list[DeptInfo]:
        return await self._client.depts()

    async def create_digital_employee(
        self, *, external_ref: str, name: str, owner_id: UUID, description: str | None = None
    ) -> DigitalEmployeeInfo:
        return await self._client.create_digital_employee(
            external_ref=external_ref, name=name, owner=owner_id, description=description
        )

    async def digital_employee(self, uid: UUID) -> DigitalEmployeeInfo:
        return await self._client.digital_employee(uid)

    async def update_digital_employee(self, uid: UUID, **fields: Any) -> DigitalEmployeeInfo:
        return await self._client.update_digital_employee(uid, **fields)

    async def set_digital_employee_enabled(self, uid: UUID, enabled: bool) -> DigitalEmployeeInfo:
        return await self._client.set_digital_employee_enabled(uid, enabled)

    async def data_checks(
        self, data_code: str, data_ids: Collection[str], user_id: UUID
    ) -> dict[str, str]:
        return await self._client.levels(data_code, data_ids, user_id)

    async def data_check(self, data_code: str, data_id: str, user_id: UUID) -> str:
        return (await self.data_checks(data_code, [data_id], user_id))[data_id]

    async def data_accessible(
        self, data_code: str, user_id: UUID, *, min_level: str = "READ"
    ) -> tuple[dict[str, str], str]:
        found = await self._client.accessible_by(data_code, user_id, min_level=min_level)
        return dict(found.items), found.type_level

    async def data_grant(
        self,
        data_code: str,
        data_id: str,
        grants: list[Grant],
        *,
        data_name: str | None = None,
        operator_id: UUID | None = None,
    ) -> None:
        names = None if data_name is None else {data_id: data_name}
        await self.data_grant_many(
            data_code, {data_id: grants}, names=names, operator_id=operator_id
        )

    async def data_grant_many(
        self,
        data_code: str,
        grants: Mapping[str, list[Grant]],
        *,
        names: Mapping[str, str] | None = None,
        operator_id: UUID | None = None,
    ) -> None:
        await self._client.write(data_code, grants, names=names, operator=operator_id)

    async def data_acls(
        self, data_code: str, data_ids: Collection[str]
    ) -> dict[str, list[GrantInfo]]:
        return await self._client.acl(data_code, data_ids)

    async def data_acl(self, data_code: str, data_id: str) -> list[GrantInfo]:
        return (await self.data_acls(data_code, [data_id]))[data_id]

    async def data_acl_update(
        self, acl_id: str, operator_id: UUID, *, level: str | None, include_sub: bool | None
    ) -> None:
        await self._client.update_grant(acl_id, operator_id, level=level, include_sub=include_sub)

    async def data_acl_delete(self, acl_id: str, operator_id: UUID) -> None:
        await self._client.revoke(acl_id, operator_id)

    async def data_rename(self, data_code: str, data_id: str, data_name: str) -> None:
        await self._client.rename(data_code, data_id, data_name)
