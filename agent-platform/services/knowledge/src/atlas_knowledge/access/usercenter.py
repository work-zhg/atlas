from __future__ import annotations

from collections.abc import Collection, Sequence
from uuid import UUID

import httpx
from atlas_tenancy import TENANT_HEADER
from atlas_ucclient import (
    Accessible,
    AuthzSnapshot,
    BatchCache,
    Fault,
    GrantInfo,
    Snapshots,
    UserCenterClient,
    UserCenterFault,
)

from ..errors import Conflict, Forbidden, Invalid, NotFound, Unavailable
from .auth import IdentityRelay
from .perms import DATA_CODE, Grant

__all__ = ["UserCenterGateway"]

type _LevelKey = tuple[str | None, str, str]
type _AccessibleKey = tuple[str | None, str, str]

_ERRORS = {
    Fault.UNAVAILABLE: Unavailable,
    Fault.APP_NOT_ENABLED: Forbidden,
    Fault.NOT_OWNER: Forbidden,
    Fault.LAST_OWNER: Conflict,
    Fault.NOT_FOUND: NotFound,
}


def _error(fault: UserCenterFault) -> Exception:
    return _ERRORS.get(fault.kind, Invalid)(fault.message)


class UserCenterGateway:
    def __init__(
        self,
        base_url: str,
        *,
        snapshot_ttl_s: float = 30.0,
        data_level_ttl_s: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = UserCenterClient(
            base_url,
            app_name="Agent 平台",
            identity=IdentityRelay.outbound_headers,
            to_error=_error,
            transport=transport,
        )
        self._snapshots = Snapshots(snapshot_ttl_s)
        self._levels: BatchCache[_LevelKey, str] = BatchCache()
        self._accessible: BatchCache[_AccessibleKey, Accessible] = BatchCache()
        self._levels_ttl = data_level_ttl_s

    async def aclose(self) -> None:
        await self._client.aclose()

    async def snapshot(self, auth_uid: str, tenant: UUID) -> AuthzSnapshot:
        return await self._snapshots.of(self._client, auth_uid, tenant)

    async def user_names(self, user_ids: Collection[str]) -> dict[str, str]:
        found = await self._client.users(user_ids)
        return {uid: u["name"] or u["account"] for uid, u in found.items()}

    @staticmethod
    def _tenant() -> str | None:
        return IdentityRelay.outbound_headers().get(TENANT_HEADER)

    async def levels(self, user_id: str, dataset_ids: Collection[str]) -> dict[str, str]:
        tenant = self._tenant()

        async def load(missing: Sequence[_LevelKey]) -> dict[_LevelKey, str]:
            found = await self._client.levels(DATA_CODE, [d for _, _, d in missing], user_id)
            return {key: found[key[2]] for key in missing}

        found = await self._levels.get_many(
            [(tenant, user_id, d) for d in dataset_ids], self._levels_ttl, load
        )
        return {dataset: level for (_, _, dataset), level in found.items()}

    async def accessible(self, user_id: str, min_level: str = "READ") -> tuple[dict[str, str], str]:
        found = await self._accessible.get(
            (self._tenant(), user_id, min_level),
            self._levels_ttl,
            lambda: self._client.accessible_by(DATA_CODE, user_id, min_level=min_level),
        )
        return dict(found.items), found.type_level

    def _changed(self) -> None:
        self._levels.clear()
        self._accessible.clear()

    async def create(self, dataset_id: str, name: str, grants: list[Grant]) -> None:
        try:
            await self._client.write(DATA_CODE, {dataset_id: grants}, names={dataset_id: name})
        finally:
            self._changed()

    async def acl(self, dataset_id: str) -> list[GrantInfo]:
        return (await self._client.acl(DATA_CODE, [dataset_id]))[dataset_id]

    async def grant(self, dataset_id: str, operator: str, grants: list[Grant]) -> None:
        try:
            await self._client.write(DATA_CODE, {dataset_id: grants}, operator=operator)
        finally:
            self._changed()

    async def update(
        self, acl_id: str, operator: str, *, level: str | None, include_sub: bool | None
    ) -> None:
        try:
            await self._client.update_grant(acl_id, operator, level=level, include_sub=include_sub)
        finally:
            self._changed()

    async def revoke(self, acl_id: str, operator: str) -> None:
        try:
            await self._client.revoke(acl_id, operator)
        finally:
            self._changed()

    async def rename(self, dataset_id: str, name: str) -> None:
        await self._client.rename(DATA_CODE, dataset_id, name)

    async def cleanup(self, dataset_id: str) -> None:
        try:
            await self._client.drop(DATA_CODE, [dataset_id])
        finally:
            self._changed()
