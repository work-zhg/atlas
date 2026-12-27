from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import and_, false, or_, true

from ..db.models import Agent
from ..errors import AgentIsArchived, Forbidden, NotFound
from .catalog import AGENT_DATA
from .principal import LEVEL_RANK, Principal
from .uc import UCClient

__all__ = ["STATUS_MIN", "AgentAccess", "Visibility", "can_see", "edit_level"]

STATUS_MIN = {"enabled": "READ", "draft": "WRITE", "archived": "OWNER"}


def _max(*levels: str) -> str:
    return max(levels, key=lambda lv: LEVEL_RANK.get(lv, 0))


def can_see(agent: Agent, level: str) -> bool:
    return LEVEL_RANK[level] >= LEVEL_RANK[STATUS_MIN.get(agent.status, "OWNER")]


def edit_level(agent: Agent) -> str:
    return "OWNER" if agent.acts_as_itself else "WRITE"


@dataclass(frozen=True)
class Visibility:
    levels: dict[UUID, str]
    type_level: str = "NONE"
    all_: bool = False

    def condition(self) -> Any:
        if self.all_:
            return true()
        conds = []
        for status, need in STATUS_MIN.items():
            if LEVEL_RANK[self.type_level] >= LEVEL_RANK[need]:
                conds.append(Agent.status == status)
                continue
            ids = [i for i, lv in self.levels.items() if LEVEL_RANK[lv] >= LEVEL_RANK[need]]
            if ids:
                conds.append(and_(Agent.status == status, Agent.agent_uuid.in_(ids)))
        return or_(*conds) if conds else false()


class AgentAccess:
    def __init__(self, uc: UCClient | None) -> None:
        self.uc = uc

    async def levels(self, principal: Principal, agents: Sequence[Agent]) -> dict[UUID, str]:
        if self.uc is None:
            return {a.agent_uuid: "OWNER" for a in agents}
        type_level = principal.data_levels.get(AGENT_DATA, "NONE")
        if LEVEL_RANK[type_level] >= LEVEL_RANK["OWNER"]:
            return {a.agent_uuid: type_level for a in agents}
        own = await self.uc.data_checks(
            AGENT_DATA, [str(a.agent_uuid) for a in agents], principal.auth_uid
        )
        return {a.agent_uuid: _max(own[str(a.agent_uuid)], type_level) for a in agents}

    async def level(self, principal: Principal, agent: Agent) -> str:
        return (await self.levels(principal, [agent]))[agent.agent_uuid]

    async def visibility(self, principal: Principal) -> Visibility:
        type_level = principal.data_levels.get(AGENT_DATA, "NONE")
        if self.uc is None or LEVEL_RANK[type_level] >= LEVEL_RANK["OWNER"]:
            return Visibility({}, type_level, all_=True)
        levels, type_level = await self.uc.data_accessible(AGENT_DATA, principal.auth_uid)
        return Visibility({u: v for k, v in levels.items() if (u := _uuid(k))}, type_level)

    async def require(self, principal: Principal, agent: Agent, need: str | None = None) -> str:
        level = await self.level(principal, agent)
        if not can_see(agent, level):
            raise NotFound(f"智能体 {agent.agent_uuid} 不存在", agent_id=str(agent.agent_uuid))
        if need is not None and LEVEL_RANK[level] < LEVEL_RANK[need]:
            raise Forbidden(_DENIED[need])
        return level

    async def require_use(self, principal: Principal, agent: Agent) -> None:
        level = await self.level(principal, agent)
        if not can_see(agent, level):
            raise Forbidden("没有使用这个智能体的权限（可能已被收回），请联系它的所有者")
        self.require_open(agent)

    @staticmethod
    def require_open(agent: Agent) -> None:
        if agent.status == "archived":
            raise AgentIsArchived(agent.name)


def _uuid(raw: str) -> UUID | None:
    try:
        return UUID(raw)
    except ValueError:
        return None


_DENIED = {
    "READ": "没有使用这个智能体的权限",
    "WRITE": "没有编辑这个智能体的权限",
    "OWNER": "只有智能体的所有者可以执行这个操作",
}
