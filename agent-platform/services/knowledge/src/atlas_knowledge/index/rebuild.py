from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from atlas_base import said
from atlas_redislock import LockBusy, LockLost, RedisLock
from atlas_tenancy import SystemReason, TenantScope, TenantSweep
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..db.models import IN_PROGRESS, LIVE_INDEX_STATUSES, IndexingStatus
from ..runtime import Runtime
from .index_versions import IndexVersions
from .loader import VectorIndex
from .repository import IndexRepository
from .vdb import VectorStore
from .versions import Target, WriteTargets

__all__ = ["Rebuilder"]

logger = logging.getLogger(__name__)

REBUILD_LOCK_TTL_S = 60.0
_COPY_BATCH = 256


class Rebuilder:
    def __init__(self, rt: Runtime, sm: async_sessionmaker[AsyncSession]) -> None:
        self._rt = rt
        self._sm = sm

    @staticmethod
    def lock_key(version_uuid: str | UUID) -> str:
        return f"kb:index_version:{version_uuid}:rebuild"

    async def run_queued(self, version_uuid: str) -> None:
        async def fetch() -> list[tuple[str, UUID]]:
            async with self._sm() as s:
                tenant = await IndexRepository(s).tenant_of(UUID(version_uuid))
            return [] if tenant is None else [(version_uuid, tenant)]

        async def handle(vid: str) -> None:
            await self.run(vid)

        await TenantSweep.each(fetch, handle)

    async def recover(
        self,
    ) -> list[str]:
        redis = self._rt.redis
        if redis is None:
            return []
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sm() as s:
                rows = await IndexRepository(s).building()
        if not rows:
            return []
        locks = await redis.mget([self.lock_key(u) for u in rows])
        stalled = [str(u) for u, holder in zip(rows, locks, strict=True) if holder is None]
        for vid in stalled:
            self._rt.dispatcher.rebuild_index(vid)
        return stalled

    async def run(self, version_uuid: str) -> None:
        vid = UUID(version_uuid)
        if self._rt.redis is None:
            await self._rebuild(vid)
            return
        try:
            async with RedisLock(
                self._rt.redis, self.lock_key(vid), ttl_s=REBUILD_LOCK_TTL_S
            ).hold():
                await self._rebuild(vid)
        except LockBusy:
            logger.info("索引版本 %s 已有重建任务在跑，跳过", vid)
        except LockLost:
            logger.warning("索引版本 %s 重建中途失去锁，已中断（巡检会续上）", vid)

    async def _rebuild(self, vid: UUID) -> None:
        async with self._sm() as s:
            version = await IndexRepository(s).version(vid)
            if version is None or version.status != "building":
                return
            ds_uuid = version.dataset_uuid
            target = WriteTargets.target(version)
            progress = dict(version.progress or {})
            store = await WriteTargets.ensure(s, self._rt, target, ds_uuid)
            source = await self._source(s, progress.get("copy_from"))
            await s.commit()
        cursor = int(progress.get("cursor") or 0)
        points = int(progress.get("points") or 0)
        count = int(progress.get("documents") or 0)
        early = [str(u) for u in progress.get("early") or []]
        try:
            while True:
                async with self._sm() as s:
                    batch = await IndexRepository(s).documents_after(ds_uuid, cursor, 50)
                if not batch:
                    break
                # 逐个：一篇一个事务，写完记一次进度，中断了从这一篇之后续上
                for doc_id, doc_uuid in batch:
                    points += await self._rewrite(ds_uuid, doc_uuid, target, source=source)
                    cursor, count = doc_id, count + 1
                    early = [u for u in early if u != str(doc_uuid)]
                    data = {
                        "cursor": cursor,
                        "documents": count,
                        "points": points,
                        "early": early,
                    }
                    if not await self._still_building(vid, data, store):
                        return
            async with self._sm() as s:
                statuses = await IndexRepository(s).document_statuses([UUID(u) for u in early])
            waiting: list[str] = []
            # 逐个：一篇一个事务重写，和 ② 一样
            for pending in early:
                status = statuses.get(pending)
                if status is None:
                    continue
                if status in IN_PROGRESS:
                    waiting.append(pending)
                elif status == IndexingStatus.COMPLETED:
                    points += await self._rewrite(ds_uuid, UUID(pending), target, source=source)
                else:
                    points += await self._rewrite(
                        ds_uuid, UUID(pending), target, done_only=True, source=source
                    )
            early = waiting
            if not await self._still_building(vid, {"points": points, "early": early}, store):
                return
            if early:
                logger.info("索引版本 %s 等 %d 个文档写完再收尾", vid, len(early))
                return
            async with self._sm() as s:
                valid = await IndexRepository(s).point_ids(ds_uuid)
            orphans = [pid for pid in await store.point_ids() if pid not in valid]
            await store.delete_by_ids(orphans)
        except Exception as exc:
            logger.exception("索引版本构建失败 %s", vid)
            async with self._sm() as s:
                version = await IndexRepository(s).version(vid)
                if version is not None:
                    version.fail(said(exc))
                    await s.commit()
            return

        async with self._sm() as s:
            version = await IndexRepository(s).version(vid)
            ds = await IndexRepository(s).dataset(ds_uuid)
            if version is None or ds is None or version.status != "building":
                return
            version.ready()
            version.note(orphans_removed=len(orphans))
            if version.auto_activate:
                await IndexVersions.switch(s, ds, version)
            await s.commit()

    async def _rewrite(
        self,
        ds_uuid: UUID,
        doc_uuid: UUID,
        target: Target,
        *,
        done_only: bool = False,
        source: VectorStore | None = None,
    ) -> int:
        async with self._sm() as s:
            ds = await IndexRepository(s).dataset(ds_uuid)
            doc = await IndexRepository(s).document(doc_uuid)
            if ds is None or doc is None:
                return 0
            segments = list(await IndexRepository(s).segments(doc_uuid, done_only=done_only))
            if source is not None:
                wanted = set(await VectorIndex(s, self._rt).point_ids(segments))
                points = [p for p in await source.points_of(str(doc_uuid)) if p.id in wanted]
                if len(points) == len(wanted):
                    store = self._rt.vectors.for_collection(*target.place)
                    for i in range(0, len(points), _COPY_BATCH):
                        await store.add(points[i : i + _COPY_BATCH])
                    return len(points)
                logger.warning(
                    "文档 %s 在原来的版本里只有 %d / %d 个向量，重新向量化",
                    doc_uuid,
                    len(points),
                    len(wanted),
                )
            statuses = {seg.uuid: seg.status for seg in segments}
            n = await VectorIndex(s, self._rt).index_segments(ds, doc, segments, targets=[target])
            for seg in segments:
                seg.status = statuses[seg.uuid]
            await s.commit()
            return n

    async def _source(self, s: AsyncSession, version_uuid: str | None) -> VectorStore | None:
        if version_uuid is None:
            return None
        v = await IndexRepository(s).version(UUID(version_uuid))
        if v is None or v.status not in LIVE_INDEX_STATUSES:
            return None
        return self._rt.vectors.for_version(v)

    async def _still_building(self, vid: UUID, data: dict[str, Any], store: VectorStore) -> bool:
        status = await self._progress(vid, data)
        if status is None or status == "deleted":
            await store.delete()
        return status == "building"

    async def _progress(self, vid: UUID, data: dict[str, Any]) -> str | None:
        async with self._sm() as s:
            version = await IndexRepository(s).version(vid)
            if version is None:
                return None
            version.note(**data)
            await s.commit()
            return version.status
