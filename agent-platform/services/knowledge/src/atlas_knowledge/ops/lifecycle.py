from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID

from atlas_opsapi import OPENED_BY_CENTER, Rejected, TenantLifecycle
from atlas_tenancy import PurgeReport, TenantNaming
from fastapi import FastAPI
from sqlalchemy import select

from ..db.models import (
    LIVE_INDEX_STATUSES,
    Base,
    ChildChunk,
    Dataset,
    Document,
    EnhanceCacheEntry,
    IndexVersion,
    KnowledgeSet,
    MetadataField,
    ProcessRule,
    QueryLog,
    Retrieval,
    Segment,
    TenantCapacity,
)
from ..db.session import get_sessionmaker
from ..document.storage import StorageNotConfigured
from ..i18n import t
from ..runtime import Runtime
from .capacity import KnowledgeCapacity

__all__ = ["PURGE_ORDER", "KnowledgeTenantLifecycle"]

PURGE_ORDER = (
    ChildChunk,
    Segment,
    QueryLog,
    Retrieval,
    MetadataField,
    IndexVersion,
    Document,
    ProcessRule,
    Dataset,
    KnowledgeSet,
    EnhanceCacheEntry,
    TenantCapacity,
)


class KnowledgeTenantLifecycle(TenantLifecycle):
    purge_order = PURGE_ORDER

    def __init__(self, app: FastAPI, capacity: KnowledgeCapacity) -> None:
        super().__init__(get_sessionmaker(), base=Base)
        self._app = app
        self._capacity = capacity

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        if "storage_bytes" not in params:
            return
        quota = params["storage_bytes"]
        if quota is not None and (
            not isinstance(quota, int) or isinstance(quota, bool) or quota < 0
        ):
            raise Rejected(t("quota.badValue"))
        async with self._sessions() as session:
            await self._capacity.set_quota(session, quota, by=OPENED_BY_CENTER)
            await session.commit()

    async def delete_external(self, tenant_uuid: UUID, budget: int) -> PurgeReport:
        rt: Runtime = self._app.state.runtime
        report = PurgeReport()
        async with self._sessions() as session:
            datasets = list(await session.scalars(select(Dataset)))
            collections = set(
                await session.scalars(
                    select(IndexVersion.collection_name).where(
                        IndexVersion.status.in_(LIVE_INDEX_STATUSES),
                        IndexVersion.shared_collection.is_(None),
                    )
                )
            )
        # 逐个：向量库没有批量删 collection 的接口
        for name in sorted(collections):
            await rt.vectors.for_collection(name).delete()
        dropped = len(collections) + await rt.vectors.drop_shared(tenant_uuid)
        if dropped:
            report.deleted["collection"] = dropped

        own = TenantNaming.object_prefix(rt.settings.oss_prefix) + "/"
        legacy = [f"{d.storage_prefix}/" for d in datasets if not d.storage_prefix.startswith(own)]
        try:
            storage = rt.storage
        except StorageNotConfigured:
            return report

        deleted = await asyncio.to_thread(storage.delete_prefixes, [own, *legacy])
        if deleted:
            report.deleted["object"] = deleted
        return report
