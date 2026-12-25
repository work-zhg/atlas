from __future__ import annotations

from collections.abc import Collection
from typing import Protocol

from atlas_ucclient import Grant, GrantInfo

__all__ = ["DATA_CODE", "DataPermissions", "Grant"]

DATA_CODE = "AtlasKnowledgeBase"


class DataPermissions(Protocol):
    async def levels(self, user_id: str, dataset_ids: Collection[str]) -> dict[str, str]: ...

    async def accessible(
        self, user_id: str, min_level: str = "READ"
    ) -> tuple[dict[str, str], str]: ...

    async def create(self, dataset_id: str, name: str, grants: list[Grant]) -> None: ...

    async def acl(self, dataset_id: str) -> list[GrantInfo]: ...

    async def grant(self, dataset_id: str, operator: str, grants: list[Grant]) -> None: ...

    async def update(
        self, acl_id: str, operator: str, *, level: str | None, include_sub: bool | None
    ) -> None: ...

    async def revoke(self, acl_id: str, operator: str) -> None: ...

    async def rename(self, dataset_id: str, name: str) -> None: ...

    async def cleanup(self, dataset_id: str) -> None: ...
