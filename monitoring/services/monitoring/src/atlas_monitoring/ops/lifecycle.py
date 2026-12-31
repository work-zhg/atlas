from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_opsapi import TenantLifecycle

from ..adoption.old import OldRule, OldRuleVersion, OldSource
from ..alerts import Alert, Notice
from ..db.base import Base
from ..db.session import Sessions
from ..notify import Channel, Message
from ..rules import Rule, RuleProgress, RuleVersion

__all__ = ["MonitoringTenantLifecycle"]


class MonitoringTenantLifecycle(TenantLifecycle):
    purge_order = (
        Notice,
        Message,
        Alert,
        RuleProgress,
        RuleVersion,
        Rule,
        Channel,
        OldRuleVersion,
        OldRule,
        OldSource,
    )

    def __init__(self, sessions: Sessions) -> None:
        super().__init__(sessions, base=Base)

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        return None
