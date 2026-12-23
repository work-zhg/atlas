"""索引版本管理（doc/knowledge-enterprise-design.html §6.2）：换向量模型不停服。

    create     新建版本（building）→ 投递后台重建；构建期间入库双写
    activate   原子切换（也用于回滚到保留着的旧版本）
    delete     删掉非 active 版本的 collection

★ 构建完成前，检索一直用旧版本；auto_activate 的版本构建完成后自动切换。
★ 旧版本退役后 collection 保留并继续双写（回滚后数据是全的），直到手动删除。
★ 订阅知识库的事件（wiring.py）：建库登记第 1 版、删库删所有 collection、加字段给每个
  collection 的 meta 建路径索引。
"""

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
from ..runtime import Runtime
from .repository import IndexRepository
from .vdb import collection_name
from .versions import WriteTargets

__all__ = ["IndexVersions", "on_dataset_created", "on_dataset_deleted", "on_field_defined"]


# ───────────────────────────── 知识库事件的订阅方


async def on_dataset_created(session: AsyncSession, rt: Runtime, ev: DatasetCreated) -> None:
    """登记第 1 版（建库时选的模型）。collection 在第一次写向量时建。"""
    session.add(
        IndexVersion(
            dataset_uuid=ev.dataset.uuid,
            version=1,
            embedding_provider=ev.embedding_provider,
            embedding_model=ev.embedding_model,
            embedding_dim=ev.embedding_dim,
            collection_name=collection_name(ev.dataset.uuid),
            status="active",
            activated_at=utcnow(),
            created_by=ev.actor,
        )
    )
    await session.flush()


async def on_dataset_deleted(session: AsyncSession, rt: Runtime, ev: DatasetDeleted) -> None:
    """删所有 collection 还在的版本，再删版本行。"""
    # 逐个：一个库最多两三个索引版本，每个版本是一个 collection
    for v in await WriteTargets.live(session, ev.dataset):
        await rt.vectors.for_collection(v.collection_name).delete()
    await IndexRepository(session).purge(ev.dataset.uuid)


async def on_field_defined(session: AsyncSession, rt: Runtime, ev: MetadataFieldDefined) -> None:
    """给每个 collection 还在的版本建这个字段的路径索引（还没建的 collection 建的时候补上）。"""
    # 逐个：一个库最多两三个索引版本，每个版本是一个 collection
    for v in await IndexRepository(session).live(ev.dataset_uuid):
        await rt.vectors.for_collection(v.collection_name).ensure_index(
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
            raise NotFound("索引版本不存在")
        return v

    async def create(
        self,
        access: DatasetAccess,
        *,
        provider: str,
        model: str,
        auto_activate: bool = False,
    ) -> IndexVersion:
        """新建版本并投递重建。调用方不用再提交：这里先提交，worker 才看得到版本。"""
        access.require_admin()
        ds = access.ds
        if await self._repo.building(ds.uuid):
            raise Conflict("已有正在构建的索引版本，请等它完成或删除后再建")
        impl = await asyncio.to_thread(self._rt.registry.embedding, provider, model)
        number = await self._repo.last_number(ds.uuid) + 1
        v = IndexVersion(
            dataset_uuid=ds.uuid,
            version=number,
            embedding_provider=provider,
            embedding_model=model,
            embedding_dim=impl.dim,
            collection_name=f"{collection_name(ds.uuid)}_v{number}",
            status="building",
            auto_activate=auto_activate,
            # 这一刻就在写向量的文档：前几批没进新 collection，重建等它们停下再补
            progress={
                "documents": 0,
                "points": 0,
                "early": [str(u) for u in await self._repo.early_documents(ds.uuid)],
            },
            created_by=access.p.uid,
        )
        await self._repo.add(v)
        await self._s.commit()
        self._rt.dispatcher.rebuild_index(str(v.uuid))
        return v

    async def change_model(
        self, access: DatasetAccess, *, provider: str | None, model: str | None
    ) -> None:
        """改库设置时换了向量模型：新建版本，后台重建完成后自动切换（§6.2）；期间检索仍用旧模型。
        没给、或和正在用的一样就什么都不做。"""
        active = await self.active(self._s, access.ds.uuid)
        want = (provider or active.embedding_provider, model or active.embedding_model)
        if want != (active.embedding_provider, active.embedding_model):
            await self.create(access, provider=want[0], model=want[1], auto_activate=True)

    async def activate(self, access: DatasetAccess, v: IndexVersion) -> IndexVersion:
        access.require_admin()
        if v.status == "active":
            return v
        if v.status not in ("ready", "retired"):
            raise Invalid(f"版本状态为 {v.status}，构建完成（ready）或已退役的版本才能切换")
        await self.switch(self._s, access.ds, v)
        await self._s.flush()
        return v

    async def delete(self, access: DatasetAccess, v: IndexVersion) -> None:
        access.require_admin()
        if v.status == "active":
            raise Invalid("不能删除正在使用的版本")
        if v.status == "deleted":
            return
        await self._rt.vectors.for_collection(v.collection_name).delete()
        v.delete()
        await self._s.flush()

    # ── 在用的版本，切换

    @staticmethod
    async def active_of(
        session: AsyncSession, dataset_uuids: Sequence[UUID]
    ) -> dict[UUID, IndexVersion]:
        """库 → 它的 active 版本。"""
        return await IndexRepository(session).active(dataset_uuids)

    @staticmethod
    async def active(session: AsyncSession, dataset_uuid: UUID) -> IndexVersion:
        found = (await IndexVersions.active_of(session, [dataset_uuid])).get(dataset_uuid)
        if found is None:  # 建库时登记第 1 版、切换在一个事务里：不该出现
            raise RuntimeError(f"知识库 {dataset_uuid} 没有在用的索引版本")
        return found

    @staticmethod
    async def switch(session: AsyncSession, ds: Dataset, version: IndexVersion) -> None:
        """切换（调用方提交事务）。旧的 active 版本退役，collection 保留用于回滚。"""
        if version.status not in ("ready", "retired", "active"):
            raise ValueError(f"版本状态为 {version.status}，不能切换")
        for v in await WriteTargets.live(session, ds):
            if v.status == "active" and v.uuid != version.uuid:
                v.retire()
        # ★ 先把旧的退役写下去：每个库只能有一个 active（部分唯一索引），回滚时旧版本 id 更小，
        #   同一次 flush 里会先改它
        await session.flush()
        version.activate()
