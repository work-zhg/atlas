from __future__ import annotations

import builtins
from collections.abc import AsyncIterator, Sequence
from typing import Any
from uuid import UUID

from ..agentplatform import AgentPlatform, UploadedOut

__all__ = ["AtlasWorkspaces"]


class AtlasWorkspaces:
    def __init__(self, atlas: AgentPlatform) -> None:
        self._atlas = atlas

    async def open(self, space_uuid: UUID, title: str) -> None:
        await self._atlas.open_workspace(space_uuid, title)

    async def release(self, space_uuids: Sequence[UUID]) -> None:
        await self._atlas.release_workspaces(space_uuids)

    async def list(self, space_uuid: UUID, dir: str) -> dict[str, Any]:
        return await self._atlas.list_files(space_uuid, dir)

    async def read(self, space_uuid: UUID, path: str) -> tuple[int, AsyncIterator[bytes]]:
        return await self._atlas.download(space_uuid, path)

    async def write(self, space_uuid: UUID, path: str, data: bytes) -> UploadedOut:
        return await self._atlas.put_file(space_uuid, path, data)

    async def missing(self, space_uuid: UUID, paths: Sequence[str]) -> builtins.list[str]:
        return await self._atlas.stat_files(space_uuid, [*paths])
