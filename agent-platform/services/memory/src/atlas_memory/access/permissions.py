from __future__ import annotations

import time
from typing import Protocol

from atlas_ucclient import Level, UserCenterClient

from ..errors import Forbidden

__all__ = ["CachedPermissions", "DataPermissions", "Level", "UCDataPermissions"]


class DataPermissions(Protocol):
    async def level(self, user_id: str, data_code: str, data_id: str) -> str: ...

    async def accessible(
        self, user_id: str, data_code: str, min_level: str = "READ"
    ) -> tuple[set[str], str]: ...

    async def register(self, data_code: str, data_id: str, data_name: str, owner: str) -> bool: ...

    async def cleanup(self, data_code: str, data_id: str) -> None: ...


class UCDataPermissions:
    def __init__(self, client: UserCenterClient) -> None:
        self._client = client

    async def level(self, user_id: str, data_code: str, data_id: str) -> str:
        return (await self._client.levels(data_code, [data_id], user_id))[data_id]

    async def accessible(
        self, user_id: str, data_code: str, min_level: str = "READ"
    ) -> tuple[set[str], str]:
        found = await self._client.accessible_by(data_code, user_id, min_level=min_level)
        return set(found.items), found.type_level

    async def register(self, data_code: str, data_id: str, data_name: str, owner: str) -> bool:
        try:
            await self._client.register(data_code, data_id, data_name, owner)
        except Forbidden as exc:
            if exc.code != "OWNER_REQUIRED":
                raise
            return False
        return True

    async def cleanup(self, data_code: str, data_id: str) -> None:
        await self._client.drop(data_code, [data_id])


class CachedPermissions:
    def __init__(self, inner: DataPermissions, ttl_s: float) -> None:
        self.inner = inner
        self._ttl = ttl_s
        self._rows: dict[tuple[str, str, str], tuple[float, str]] = {}

    async def level(self, user_id: str, data_code: str, data_id: str) -> str:
        key = (user_id, data_code, data_id)
        row = self._rows.get(key)
        if row is not None and row[0] >= time.monotonic():
            return row[1]
        level = await self.inner.level(user_id, data_code, data_id)
        if level != "NONE" and self._ttl > 0:
            if len(self._rows) > 50_000:
                self._rows.clear()
            self._rows[key] = (time.monotonic() + self._ttl, level)
        return level

    async def accessible(
        self, user_id: str, data_code: str, min_level: str = "READ"
    ) -> tuple[set[str], str]:
        return await self.inner.accessible(user_id, data_code, min_level)

    async def register(self, data_code: str, data_id: str, data_name: str, owner: str) -> bool:
        return await self.inner.register(data_code, data_id, data_name, owner)

    async def cleanup(self, data_code: str, data_id: str) -> None:
        await self.inner.cleanup(data_code, data_id)
        for key in [k for k in self._rows if k[1] == data_code and k[2] == data_id]:
            self._rows.pop(key, None)
