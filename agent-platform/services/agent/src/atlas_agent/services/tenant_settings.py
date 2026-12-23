"""租户设置（c4-model/agent/code-tenant-settings.html · TenantSettings）。

一个租户的设置都存在应用配置库的租户设置里，没改过就用系统值：默认智能体（首页输入框默认用哪个）、
每人上限。每人上限直接经应用配置库的租户设置接口改，这里只读。
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..capacity import CapacityService, TenantUsage, Used
from ..errors import InvalidReference
from ..runtime_config import RuntimeConfig
from .agent import AgentService

__all__ = ["SettingsView", "TenantSettings"]


@dataclass(frozen=True)
class SettingsView:
    default_agent: UUID | None
    #: 每人上限，0 = 不限
    per_person: Used
    #: 本租户的份额和用量（只读，份额由运营中心定）
    usage: TenantUsage


class TenantSettings:
    """都是当前租户的（TenantScope）。"""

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
        """agent_id 为空 = 取消默认。只能设本租户已启用的智能体。"""
        if agent_id is not None:
            agent = await agents.agent(agent_id)
            if agent.status != "enabled":
                raise InvalidReference("只有已启用的智能体能设为默认", agent_id=str(agent_id))
        await self._config.set_default_agent(str(agent_id or ""), by=by)
