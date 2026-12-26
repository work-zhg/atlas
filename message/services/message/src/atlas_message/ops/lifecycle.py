from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_opsapi import TenantLifecycle
from atlas_servicekit import Sessions

from ..accounts import Contact
from ..bots import Bot
from ..db.base import Base
from ..delivery import Delivery
from ..inbound import Chat, Inbound
from ..outbound import Live, Match, Outbound, Recipient, Send

__all__ = ["MessageTenantLifecycle"]


class MessageTenantLifecycle(TenantLifecycle):
    purge_order = (Bot, Match, Recipient, Send, Outbound, Live, Delivery, Inbound, Chat, Contact)

    def __init__(self, sessions: Sessions) -> None:
        super().__init__(sessions, base=Base)

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        return None
