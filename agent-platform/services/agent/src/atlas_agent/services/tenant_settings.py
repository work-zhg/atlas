from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..capacity import CapacityService, TenantUsage, Used
from ..errors import InvalidReference
from ..params import RuntimeConfig
from .agent import AgentService

__all__ = ["SettingsView", "TenantSettings"]


@dataclass(frozen=True)
class SettingsView:
    default_agent: UUID | None
    per_person: Used
    usage: TenantUsage


class TenantSettings:
    def __init__(self, config: RuntimeConfig, capacity: CapacityService) -> None:
        self._config = config
        self._capacity = capacity

    async def view(self, session: AsyncSession) -> SettingsView:
        return SettingsView(
            default_agent=await self.default_agent(),
            per_person=Used(*await self._config.per_person()),
            usage=await self._capacity.usage(session),
        )

    async def default_agent(self) -> UUID | None:
        try:
            return UUID(await self._config.default_agent())
        except ValueError:
            return None

    async def set_default_agent(
        self, agents: AgentService, agent_id: UUID | None, *, by: str
    ) -> None:
        if agent_id is not None:
            agent = await agents.agent(agent_id)
            if agent.status != "enabled":
                raise InvalidReference("只有已启用的智能体能设为默认", agent_id=str(agent_id))
        await self._config.set_default_agent(str(agent_id or ""), by=by)
