from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, status
from pydantic import BaseModel

from ...auth.agent_access import AgentAccess
from ...auth.authz import PrincipalDep
from ...bots import AgentBots, message_client
from ...deps import SessionDep, SettingsDep
from ...settings import Settings

router = APIRouter(prefix="/agents/{agent_id}/bots", tags=["bots"])


class AgentBotOut(BaseModel):
    id: UUID
    name: str | None = None
    status: str
    reason: str | None = None
    connected: bool = False
    last_in_at: str | None = None


class AgentChannelOut(BaseModel):
    code: str
    name: str
    bot: AgentBotOut | None


class AgentBotsOut(BaseModel):
    enabled: bool
    can_manage: bool
    channels: list[AgentChannelOut]


class BotCandidateOut(BaseModel):
    id: UUID
    name: str
    connected: bool
    taken: bool


class BotCandidatesOut(BaseModel):
    items: list[BotCandidateOut]
    total: int


class AgentBotIn(BaseModel):
    bot_id: UUID


def _bots(request: Request, session: SessionDep, settings: Settings) -> AgentBots:
    return AgentBots(session, AgentAccess(request.app.state.uc), message_client(settings))


async def _view(bots: AgentBots, principal: PrincipalDep, agent_id: UUID) -> AgentBotsOut:
    items, can_manage = await bots.list(principal, agent_id)
    channels = []
    for item in items:
        bot = None
        if item.row is not None:
            live = item.live or {"status": "missing"}
            bot = AgentBotOut(
                id=item.row.bot_uuid,
                name=live.get("name"),
                status=live["status"],
                reason=live.get("reason"),
                connected=bool(live.get("connected")),
                last_in_at=live.get("last_in_at"),
            )
        channels.append(AgentChannelOut.model_validate({**item.channel, "bot": bot}))
    return AgentBotsOut(enabled=True, can_manage=can_manage, channels=channels)


@router.get("", response_model=AgentBotsOut)
async def list_bots(
    agent_id: UUID,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
) -> AgentBotsOut:
    if not settings.message_url:
        return AgentBotsOut(enabled=False, can_manage=False, channels=[])
    return await _view(_bots(request, session, settings), principal, agent_id)


@router.get("/{channel}/candidates", response_model=BotCandidatesOut)
async def bot_candidates(
    agent_id: UUID,
    channel: str,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
    q: Annotated[str, Query(max_length=50)] = "",
) -> BotCandidatesOut:
    """归 Agent 平台的机器人，最多 20 个，其余的按名称搜索；taken 是已被其他智能体使用。"""
    items, total = await _bots(request, session, settings).candidates(
        principal, agent_id, channel, q
    )
    return BotCandidatesOut(
        items=[
            BotCandidateOut(
                id=c.bot["id"], name=c.bot["name"], connected=c.bot["connected"], taken=c.taken
            )
            for c in items
        ],
        total=total,
    )


@router.put("/{channel}", response_model=AgentBotsOut)
async def select_bot(
    agent_id: UUID,
    channel: str,
    payload: AgentBotIn,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
) -> AgentBotsOut:
    """选用或更换这个渠道的机器人。机器人在消息服务创建和维护。"""
    bots = _bots(request, session, settings)
    await bots.select(principal, agent_id, channel, payload.bot_id)
    return await _view(bots, principal, agent_id)


@router.delete("/{channel}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_bot(
    agent_id: UUID,
    channel: str,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
) -> None:
    """只解除关联，机器人还在消息服务，可以给别的智能体用。"""
    await _bots(request, session, settings).remove(principal, agent_id, channel)
