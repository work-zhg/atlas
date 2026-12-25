from __future__ import annotations

from typing import Any
from uuid import UUID

from ..agentplatform import AgentPlatform

__all__ = ["MCP_SERVICE", "AtlasSessions"]

MCP_SERVICE = "teamflow"


class AtlasSessions:
    def __init__(self, atlas: AgentPlatform) -> None:
        self._atlas = atlas

    async def create_thread(self, agent_id: str, *, app_workspace: UUID, title: str) -> str:
        return await self._atlas.create_thread(
            agent_id,
            title=title,
            app_workspace=app_workspace,
            platform_services=[MCP_SERVICE],
        )

    async def send(self, thread_id: str, content: list[dict[str, Any]], *, idem: str) -> str:
        return await self._atlas.create_run(thread_id, content, idempotency_key=idem)

    async def cancel(self, run_id: str) -> None:
        await self._atlas.cancel_run(run_id)
