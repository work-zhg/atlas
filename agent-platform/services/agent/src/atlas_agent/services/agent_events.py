from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

__all__ = ["AgentArchived", "AgentArchivedListener"]


@dataclass(frozen=True)
class AgentArchived:
    agent_uuid: UUID
    archived_by: UUID | None


class AgentArchivedListener(Protocol):
    async def on_agent_archived(self, event: AgentArchived) -> int: ...
