from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_opsapi import TenantLifecycle
from atlas_servicekit import Sessions
from atlas_tenancy import PurgeReport

from ..content import ContentKeys, ContentStore
from ..conversations import ConversationChange, ConversationProject
from ..db.base import Base
from ..members import RoleSync, SyncedMember
from ..projects import Project
from ..search import Document, ProjectIndex

__all__ = ["WikiTenantLifecycle"]


class WikiTenantLifecycle(TenantLifecycle):
    purge_order = (
        ConversationChange,
        ConversationProject,
        Document,
        ProjectIndex,
        SyncedMember,
        RoleSync,
        Project,
    )

    def __init__(self, sessions: Sessions, store: ContentStore) -> None:
        super().__init__(sessions, base=Base)
        self._store = store

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        return None

    async def delete_external(self, tenant_uuid: UUID, budget: int) -> PurgeReport:
        report = PurgeReport()
        gone, more = await self._store.purge(ContentKeys.tenant(tenant_uuid), budget)
        if gone:
            report.deleted["object"] = gone
        report.remaining = more
        return report
