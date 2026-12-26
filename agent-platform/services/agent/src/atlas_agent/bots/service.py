from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.agent_access import AgentAccess
from ..auth.principal import LEVEL_RANK, Principal
from ..db.models import Agent, AgentBot
from ..db.session import fetch_one
from ..errors import Conflict, NotFound
from .client import MessageClient

__all__ = ["AgentBots", "BotExists", "ChannelBot"]


class BotExists(Conflict):
    code = "BOT_EXISTS"


@dataclass(frozen=True)
class ChannelBot:
    channel: dict[str, Any]
    row: AgentBot | None
    live: dict[str, Any] | None


class AgentBots:
    def __init__(self, session: AsyncSession, access: AgentAccess, client: MessageClient) -> None:
        self._session = session
        self._access = access
        self._client = client

    async def list(self, principal: Principal, agent_id: UUID) -> tuple[list[ChannelBot], bool]:
        agent = await self._agent(agent_id)
        level = await self._access.require(principal, agent)
        rows = {
            b.channel: b
            for b in await self._session.scalars(
                select(AgentBot).where(AgentBot.agent_uuid == agent_id)
            )
        }
        channels = await self._client.channels()
        live = await self._client.bots([b.bot_uuid for b in rows.values()])
        items = [
            ChannelBot(c, row, live.get(str(row.bot_uuid)) if row is not None else None)
            for c in channels
            for row in (rows.get(c["code"]),)
        ]
        return items, LEVEL_RANK[level] >= LEVEL_RANK["OWNER"]

    async def add(
        self,
        principal: Principal,
        agent_id: UUID,
        channel: str,
        credential: Mapping[str, str],
        options: Mapping[str, str],
    ) -> None:
        agent = await self._owned(principal, agent_id)
        row = AgentBot(
            bot_uuid=uuid7(), agent_uuid=agent_id, channel=channel, created_by_uuid=principal.uid
        )
        try:
            async with self._session.begin_nested():
                self._session.add(row)
        except IntegrityError as exc:
            raise BotExists("这个智能体在这个渠道里已经有机器人了，先删掉再添加") from exc
        name = agent.name[:50]
        await self._session.commit()
        try:
            await self._client.create_bot(
                row.bot_uuid, channel=channel, name=name, credential=credential, options=options
            )
        except Exception:
            await self._client.delete_bot(row.bot_uuid)
            await self._session.delete(row)
            await self._session.commit()
            raise

    async def replace_credential(
        self, principal: Principal, agent_id: UUID, channel: str, credential: Mapping[str, str]
    ) -> None:
        await self._owned(principal, agent_id)
        await self._client.replace_credential(
            (await self._bot(agent_id, channel)).bot_uuid, credential
        )

    async def set_options(
        self, principal: Principal, agent_id: UUID, channel: str, options: Mapping[str, str]
    ) -> None:
        await self._owned(principal, agent_id)
        await self._client.set_options((await self._bot(agent_id, channel)).bot_uuid, options)

    async def remove(self, principal: Principal, agent_id: UUID, channel: str) -> None:
        await self._owned(principal, agent_id)
        row = await self._bot(agent_id, channel)
        await self._client.delete_bot(row.bot_uuid)
        await self._session.delete(row)

    async def _agent(self, agent_id: UUID) -> Agent:
        agent = await fetch_one(self._session, Agent, Agent.agent_uuid == agent_id)
        if agent is None:
            raise NotFound(f"智能体 {agent_id} 不存在", agent_id=str(agent_id))
        return agent

    async def _owned(self, principal: Principal, agent_id: UUID) -> Agent:
        agent = await self._agent(agent_id)
        await self._access.require(principal, agent, "OWNER")
        return agent

    async def _bot(self, agent_id: UUID, channel: str) -> AgentBot:
        row = await fetch_one(
            self._session, AgentBot, AgentBot.agent_uuid == agent_id, AgentBot.channel == channel
        )
        if row is None:
            raise NotFound("这个智能体在这个渠道里没有机器人", channel=channel)
        return row
