from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.agent_access import AgentAccess
from ..auth.principal import LEVEL_RANK, Principal
from ..db.models import Agent, AgentBot
from ..db.session import fetch_one
from ..errors import Conflict, NotFound
from ..i18n import t
from .client import MessageClient

__all__ = ["AgentBots", "BotTaken", "BotUnavailable", "Candidate", "ChannelBot"]


class BotTaken(Conflict):
    code = "BOT_TAKEN"


class BotUnavailable(Conflict):
    code = "BOT_UNAVAILABLE"


@dataclass(frozen=True)
class ChannelBot:
    channel: dict[str, Any]
    row: AgentBot | None
    live: dict[str, Any] | None


@dataclass(frozen=True)
class Candidate:
    bot: dict[str, Any]
    taken: bool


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
        channels = [c for c in await self._client.channels() if c.get("kind", "app") == "app"]
        live = await self._client.bots([b.bot_uuid for b in rows.values()])
        items = [
            ChannelBot(c, row, live.get(str(row.bot_uuid)) if row is not None else None)
            for c in channels
            for row in (rows.get(c["code"]),)
        ]
        return items, LEVEL_RANK[level] >= LEVEL_RANK["OWNER"]

    async def candidates(
        self, principal: Principal, agent_id: UUID, channel: str, q: str
    ) -> tuple[Sequence[Candidate], int]:
        await self._owned(principal, agent_id)
        found = await self._client.selectable(channel=channel, q=q)
        ids = [UUID(b["id"]) for b in found["items"]]
        taken = set(
            await self._session.scalars(
                select(AgentBot.bot_uuid).where(
                    AgentBot.bot_uuid.in_(ids), AgentBot.agent_uuid != agent_id
                )
            )
        )
        items = [Candidate(b, UUID(b["id"]) in taken) for b in found["items"]]
        return items, int(found["total"])

    async def select(
        self, principal: Principal, agent_id: UUID, channel: str, bot_id: UUID
    ) -> None:
        await self._owned(principal, agent_id)
        bot = (await self._client.bots([bot_id])).get(str(bot_id))
        if bot is None or bot["channel"] != channel or bot["status"] != "ready":
            raise BotUnavailable(t("bot.pickAnother"))
        row = await self._find(agent_id, channel)
        try:
            async with self._session.begin_nested():
                if row is None:
                    row = AgentBot(agent_uuid=agent_id, channel=channel)
                    self._session.add(row)
                row.bot_uuid, row.created_by_uuid = bot_id, principal.uid
        except IntegrityError as exc:
            raise BotTaken(t("bot.taken")) from exc

    async def remove(self, principal: Principal, agent_id: UUID, channel: str) -> None:
        await self._owned(principal, agent_id)
        row = await self._find(agent_id, channel)
        if row is None:
            raise NotFound(t("bot.noneSelected"), channel=channel)
        await self._session.delete(row)

    async def _agent(self, agent_id: UUID) -> Agent:
        agent = await fetch_one(self._session, Agent, Agent.agent_uuid == agent_id)
        if agent is None:
            raise NotFound(t("agent.missing", agent_id=agent_id), agent_id=str(agent_id))
        return agent

    async def _owned(self, principal: Principal, agent_id: UUID) -> Agent:
        agent = await self._agent(agent_id)
        await self._access.require(principal, agent, "OWNER")
        return agent

    async def _find(self, agent_id: UUID, channel: str) -> AgentBot | None:
        return await fetch_one(
            self._session, AgentBot, AgentBot.agent_uuid == agent_id, AgentBot.channel == channel
        )
