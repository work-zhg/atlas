from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_opsapi import TenantLifecycle

from ..business.model import (
    BizAlert,
    BizChannel,
    BizMessage,
    Notice,
    Rule,
    RuleVersion,
    Source,
)
from ..db.base import Base
from ..db.session import Sessions

__all__ = ["MonitoringTenantLifecycle"]


class MonitoringTenantLifecycle(TenantLifecycle):
    purge_order = (Notice, BizMessage, BizAlert, RuleVersion, Rule, BizChannel, Source)

    def __init__(self, sessions: Sessions) -> None:
        super().__init__(sessions, base=Base)

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        return None
