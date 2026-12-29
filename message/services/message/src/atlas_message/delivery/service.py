from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from atlas_notices import Notices
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..access.systems import SystemRegistry
from ..bots import Bot
from ..db.queue import retry_at
from ..i18n import t
from ..notices import WORK_READY
from .client import SystemClient
from .model import Delivery, DeliveryKind, DeliveryStatus

__all__ = ["BotStateSink", "DeliveryService"]

logger = logging.getLogger(__name__)

GIVE_UP = timedelta(hours=24)
TELL_AFTER = timedelta(minutes=5)

type TellBusy = Callable[[AsyncSession, UUID], Awaitable[None]]


class DeliveryService:
    def __init__(
        self,
        session: AsyncSession,
        systems: SystemRegistry,
        client: SystemClient,
        notices: Notices,
        tell_busy: TellBusy,
    ) -> None:
        self._session = session
        self._systems = systems
        self._client = client
        self._notices = notices
        self._tell_busy = tell_busy

    def put(
        self,
        system: str,
        kind: DeliveryKind,
        order_key: str,
        body: dict[str, Any],
        *,
        inbound_uuid: UUID | None = None,
        chat_uuid: UUID | None = None,
        uid: str | None = None,
    ) -> None:
        if not self._systems.receives(system):
            return
        self._session.add(
            Delivery(
                system=system,
                kind=kind,
                order_key=order_key,
                body=body,
                inbound_uuid=inbound_uuid,
                chat_uuid=chat_uuid,
                uid=uid,
                status=DeliveryStatus.WAITING.value,
            )
        )
        self._notices.after_commit(self._session, WORK_READY)

    async def push(self, delivery_uuid: UUID) -> None:
        d = await self._get(delivery_uuid)
        if d is None or d.status != DeliveryStatus.WAITING:
            return
        system = self._systems.find(d.system)
        url, tenant, uid = system and system.receive_url, d.tenant_uuid, d.uid
        body = {"id": str(d.delivery_uuid), "type": d.kind, **(d.body or {})}
        await self._session.commit()

        error = await self._client.post(url, tenant, uid, body) if url else t("system.disconnected")

        d = await self._get(delivery_uuid)
        if d is None or d.status != DeliveryStatus.WAITING:
            return
        now = utcnow()
        d.problem = error
        if error is None:
            d.status, d.delivered_at = DeliveryStatus.DELIVERED.value, now
            self._notices.after_commit(self._session, WORK_READY)
            return
        waited = now - d.created_at
        logger.warning(
            "投递没送到：%s → %s，第 %s 次：%s", d.delivery_uuid, d.system, d.attempts, error
        )
        if waited >= GIVE_UP:
            d.status = DeliveryStatus.FAILED.value
            return
        d.next_try_at = retry_at(d.attempts)
        late = d.next_try_at - d.created_at >= TELL_AFTER
        if late and d.told_at is None and d.chat_uuid is not None:
            d.told_at = now
            await self._tell_busy(self._session, d.chat_uuid)

    async def _get(self, delivery_uuid: UUID) -> Delivery | None:
        return await self._session.scalar(
            select(Delivery)
            .where(Delivery.delivery_uuid == delivery_uuid)
            .execution_options(populate_existing=True)
        )


class BotStateSink:
    def __init__(self, delivery: DeliveryService) -> None:
        self._delivery = delivery

    async def changed(self, bot: Bot) -> None:
        self._delivery.put(
            bot.owner_system,
            "bot_state",
            f"bot:{bot.bot_uuid}",
            {"bot_id": str(bot.bot_uuid), "status": str(bot.status), "reason": bot.problem},
        )
