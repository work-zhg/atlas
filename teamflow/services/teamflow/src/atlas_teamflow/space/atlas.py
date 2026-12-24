"""AtlasWorkspaces：调 Agent 平台的应用工作空间接口（c4-model/teamflow/code-space.html）。

以流程空间为根列、读、写、查。请求头带当前用户和租户，X-Caller-App 写 teamflow——Agent 平台只认
登记它的应用。
"""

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
        """按编号幂等。"""
        await self._atlas.open_workspace(space_uuid, title)

    async def release(self, space_uuids: Sequence[UUID]) -> None:
        """删目录、标已释放；释放过的、没有的跳过。"""
        await self._atlas.release_workspaces(space_uuids)

    async def list(self, space_uuid: UUID, dir: str) -> dict[str, Any]:
        return await self._atlas.list_files(space_uuid, dir)

    async def read(self, space_uuid: UUID, path: str) -> tuple[int, AsyncIterator[bytes]]:
        """→ (大小, 字节流)。"""
        return await self._atlas.download(space_uuid, path)

    async def write(self, space_uuid: UUID, path: str, data: bytes) -> UploadedOut:
        return await self._atlas.put_file(space_uuid, path, data)

    async def missing(self, space_uuid: UUID, paths: Sequence[str]) -> builtins.list[str]:
        """这些路径里不存在的。"""
        return await self._atlas.stat_files(space_uuid, [*paths])
