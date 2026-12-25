from __future__ import annotations

import logging
from datetime import timedelta
from typing import Literal
from uuid import UUID

from atlas_base import utcnow
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import BotConversation, BotInbox

__all__ = ["QUIET", "BotEvent", "BotSender", "receive"]

logger = logging.getLogger(__name__)

QUIET = timedelta(seconds=2)


class BotSender(BaseModel):
    uid: UUID
    name: str = ""


class BotEvent(BaseModel):
    id: UUID
    type: str
    bot_id: UUID
    chat_id: UUID | None = None
    chat_kind: Literal["single", "group"] = "single"
    sender: BotSender | None = Field(default=None, alias="from")
    text: str = ""
    skipped: list[str] = Field(default_factory=list)
    status: str | None = None


async def receive(session: AsyncSession, event: BotEvent) -> None:
    if event.type != "message" or event.chat_id is None or event.sender is None:
        logger.info("机器人 %s：%s %s", event.bot_id, event.type, event.status or "")
        return
    now = utcnow()
    conversation = await _conversation(session, event)
    try:
        async with session.begin_nested():
            session.add(
                BotInbox(
                    inbox_uuid=event.id,
                    chat_uuid=event.chat_id,
                    uid=event.sender.uid,
                    sender_name=event.sender.name,
                    text=event.text.strip(),
                    skipped=event.skipped,
                    received_at=now,
                )
            )
    except IntegrityError:
        return
    conversation.next_at = now if conversation.run_uuid is not None else now + QUIET


async def _conversation(session: AsyncSession, event: BotEvent) -> BotConversation:
    found = (
        select(BotConversation).where(BotConversation.chat_uuid == event.chat_id).with_for_update()
    )
    row = await session.scalar(found)
    if row is None:
        try:
            async with session.begin_nested():
                row = BotConversation(
                    chat_uuid=event.chat_id,
                    bot_uuid=event.bot_id,
                    chat_kind=event.chat_kind,
                    told=[],
                )
                session.add(row)
        except IntegrityError:
            row = (await session.scalars(found)).one()
    return row
