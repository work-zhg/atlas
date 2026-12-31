from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import AgentBot
from ..params import RuntimeConfig
from .client import MessageClient

__all__ = ["SenderBot"]


class SenderBot:
    def __init__(self, session: AsyncSession, client: MessageClient, config: RuntimeConfig) -> None:
        self._session = session
        self._client = client
        self._config = config

    async def of(self, agent: UUID, channel: str | None = None) -> UUID | None:
        default = await self._config.default_agent_id()
        owners = [agent] if default in (None, agent) else [agent, default]
        among = () if channel is None else (AgentBot.channel == channel,)
        rows = (
            await self._session.scalars(
                select(AgentBot)
                .where(AgentBot.agent_uuid.in_(owners), *among)
                .order_by(AgentBot.id)
            )
        ).all()
        live = await self._client.bots([b.bot_uuid for b in rows])
        ready = [b for b in rows if live.get(str(b.bot_uuid), {}).get("status") == "ready"]
        own = [b for b in ready if b.agent_uuid == agent]
        return next((b.bot_uuid for b in (*own, *ready)), None)
