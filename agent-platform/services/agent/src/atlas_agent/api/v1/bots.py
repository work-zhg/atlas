from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, Field, SecretStr, StringConstraints

from ...auth.agent_access import AgentAccess
from ...auth.authz import PrincipalDep
from ...bots import AgentBots, message_client
from ...deps import SessionDep, SettingsDep
from ...settings import Settings

router = APIRouter(prefix="/agents/{agent_id}/bots", tags=["bots"])


class BotFieldOut(BaseModel):
    code: str
    label: str
    secret: bool


class BotOptionOut(BaseModel):
    code: str
    label: str
    hint: str


class AgentBotOut(BaseModel):
    status: str
    reason: str | None = None
    connected: bool = False
    last_in_at: str | None = None
    created_at: str
    options: dict[str, str] = Field(default_factory=dict)


class AgentChannelOut(BaseModel):
    code: str
    name: str
    fields: list[BotFieldOut]
    steps: list[str]
    options: list[BotOptionOut] = Field(default_factory=list)
    bot: AgentBotOut | None


class AgentBotsOut(BaseModel):
    enabled: bool
    can_manage: bool
    channels: list[AgentChannelOut]


class BotCredentialIn(BaseModel):
    credential: dict[str, SecretStr] = Field(max_length=20)

    def plain(self) -> dict[str, str]:
        return {k: v.get_secret_value() for k, v in self.credential.items()}


class BotOptionsIn(BaseModel):
    options: dict[str, Annotated[str, StringConstraints(max_length=200)]] = Field(
        default_factory=dict, max_length=20
    )


class AgentBotIn(BotCredentialIn, BotOptionsIn):
    channel: str = Field(min_length=1, max_length=32)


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
                status=live["status"],
                reason=live.get("reason"),
                connected=bool(live.get("connected")),
                last_in_at=live.get("last_in_at"),
                created_at=item.row.created_at.isoformat(),
                options=live.get("options") or {},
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


@router.post("", response_model=AgentBotsOut, status_code=status.HTTP_201_CREATED)
async def add_bot(
    agent_id: UUID,
    payload: AgentBotIn,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
) -> AgentBotsOut:
    bots = _bots(request, session, settings)
    await bots.add(principal, agent_id, payload.channel, payload.plain(), payload.options)
    return await _view(bots, principal, agent_id)


@router.put("/{channel}/credential", response_model=AgentBotsOut)
async def replace_bot_credential(
    agent_id: UUID,
    channel: str,
    payload: BotCredentialIn,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
) -> AgentBotsOut:
    bots = _bots(request, session, settings)
    await bots.replace_credential(principal, agent_id, channel, payload.plain())
    return await _view(bots, principal, agent_id)


@router.put("/{channel}/options", response_model=AgentBotsOut)
async def set_bot_options(
    agent_id: UUID,
    channel: str,
    payload: BotOptionsIn,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
) -> AgentBotsOut:
    """渠道的可选设置，例如钉钉的 AI 卡片模板；没给的项清空。"""
    bots = _bots(request, session, settings)
    await bots.set_options(principal, agent_id, channel, payload.options)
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
    await _bots(request, session, settings).remove(principal, agent_id, channel)
