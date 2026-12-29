from __future__ import annotations

import asyncio
from collections.abc import Sequence
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy.ext.asyncio import AsyncSession

from ..access.permission import DatasetAccess
from ..dataset.events import DatasetCreated, DatasetDeleted, MetadataFieldDefined
from ..db.models import Dataset, IndexVersion
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..runtime import Runtime
from .repository import IndexRepository
from .vdb import collection_name, shared_collection_name
from .versions import WriteTargets

__all__ = ["IndexVersions", "on_dataset_created", "on_dataset_deleted", "on_field_defined"]


async def on_dataset_created(session: AsyncSession, rt: Runtime, ev: DatasetCreated) -> None:
    session.add(
        IndexVersion(
            dataset_uuid=ev.dataset.uuid,
            version=1,
            embedding_provider=ev.embedding_provider,
            embedding_model=ev.embedding_model,
            embedding_dim=ev.embedding_dim,
            collection_name=collection_name(ev.dataset.uuid),
            shared_collection=shared_collection_name(
                ev.dataset.tenant_uuid, ev.embedding_provider, ev.embedding_model, ev.embedding_dim
            ),
            status="active",
            activated_at=utcnow(),
            created_by=ev.actor,
        )
    )
    await session.flush()


async def on_dataset_deleted(session: AsyncSession, rt: Runtime, ev: DatasetDeleted) -> None:
    repo = IndexRepository(session)
    # 逐个：一个库最多几个索引版本，各在各的表或分区里
    for v in await repo.history(ev.dataset.uuid):
        if v.status != "deleted":
            await rt.vectors.for_version(v).delete()
    await repo.purge(ev.dataset.uuid)


async def on_field_defined(session: AsyncSession, rt: Runtime, ev: MetadataFieldDefined) -> None:
    # 逐个：一个库最多两三个索引版本，各在各的表或分区里
    for v in await IndexRepository(session).live(ev.dataset_uuid):
        await rt.vectors.for_version(v).ensure_index(
            f"meta.{ev.field.name}", WriteTargets.index_kind(ev.field)
        )


class IndexVersions:
    def __init__(self, session: AsyncSession, rt: Runtime) -> None:
        self._s = session
        self._rt = rt
        self._repo = IndexRepository(session)

    async def list(self, ds: Dataset) -> list[IndexVersion]:
        return await self._repo.history(ds.uuid)

    async def get(self, ds: Dataset, version_uuid: UUID) -> IndexVersion:
        v = await self._repo.version(version_uuid)
        if v is None or v.dataset_uuid != ds.uuid:
            raise NotFound(t("index.missing"))
        return v

    async def create(
        self,
        access: DatasetAccess,
        *,
        provider: str,
        model: str,
        auto_activate: bool = False,
    ) -> IndexVersion:
        access.require_admin()
        if await self._repo.building(access.ds.uuid):
            raise Conflict(t("index.building"))
        impl = await asyncio.to_thread(self._rt.registry.embedding, provider, model)
        return await self._build(
            access.ds, provider, model, impl.dim, auto_activate=auto_activate, by=access.p.uid
        )

    async def share(self, ds: Dataset) -> IndexVersion | None:
        active = await self.active(self._s, ds.uuid)
        if active.shared_collection or await self._repo.building(ds.uuid):
            return None
        return await self._build(
            ds,
            active.embedding_provider,
            active.embedding_model,
            active.embedding_dim,
            auto_activate=True,
            by="system",
            copy_from=str(active.uuid),
        )

    async def _build(
        self,
        ds: Dataset,
        provider: str,
        model: str,
        dim: int,
        *,
        auto_activate: bool,
        by: str,
        **progress: str,
    ) -> IndexVersion:
        number = await self._repo.last_number(ds.uuid) + 1
        v = IndexVersion(
            dataset_uuid=ds.uuid,
            version=number,
            embedding_provider=provider,
            embedding_model=model,
            embedding_dim=dim,
            collection_name=f"{collection_name(ds.uuid)}_v{number}",
            shared_collection=shared_collection_name(ds.tenant_uuid, provider, model, dim),
            status="building",
            auto_activate=auto_activate,
            progress={
                "documents": 0,
                "points": 0,
                "early": [str(u) for u in await self._repo.early_documents(ds.uuid)],
                **progress,
            },
            created_by=by,
        )
        await self._repo.add(v)
        await self._s.commit()
        self._rt.dispatcher.rebuild_index(str(v.uuid))
        return v

    async def change_model(
        self, access: DatasetAccess, *, provider: str | None, model: str | None
    ) -> None:
        active = await self.active(self._s, access.ds.uuid)
        want = (provider or active.embedding_provider, model or active.embedding_model)
        if want != (active.embedding_provider, active.embedding_model):
            await self.create(access, provider=want[0], model=want[1], auto_activate=True)

    async def activate(self, access: DatasetAccess, v: IndexVersion) -> IndexVersion:
        access.require_admin()
        if v.status == "active":
            return v
        if v.status not in ("ready", "retired"):
            raise Invalid(t("index.cantSwitch", status=v.status))
        await self.switch(self._s, access.ds, v)
        await self._s.flush()
        return v

    async def delete(self, access: DatasetAccess, v: IndexVersion) -> None:
        access.require_admin()
        if v.status == "active":
            raise Invalid(t("index.inUse"))
        if v.status == "deleted":
            return
        await self._rt.vectors.for_version(v).delete()
        v.delete()
        await self._s.flush()

    @staticmethod
    async def active_of(
        session: AsyncSession, dataset_uuids: Sequence[UUID]
    ) -> dict[UUID, IndexVersion]:
        return await IndexRepository(session).active(dataset_uuids)

    @staticmethod
    async def active(session: AsyncSession, dataset_uuid: UUID) -> IndexVersion:
        found = (await IndexVersions.active_of(session, [dataset_uuid])).get(dataset_uuid)
        if found is None:
            raise RuntimeError(f"知识库 {dataset_uuid} 没有在用的索引版本")
        return found

    @staticmethod
    async def switch(session: AsyncSession, ds: Dataset, version: IndexVersion) -> None:
        if version.status not in ("ready", "retired", "active"):
            raise ValueError(t("index.notSwitchable", status=version.status))
        for v in await WriteTargets.live(session, ds):
            if v.status == "active" and v.uuid != version.uuid:
                v.retire()
        await session.flush()
        version.activate()
