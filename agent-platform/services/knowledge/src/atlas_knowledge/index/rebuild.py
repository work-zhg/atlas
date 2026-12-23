"""后台重建一个索引版本（doc/knowledge-enterprise-design.html §6.2）：用新模型为所有已完成的文档重新
向量化，写进新 collection；完成后（auto_activate 的）直接切换。

★ 构建期间新入库的文档：入库每一批写向量前读一次 WriteTargets，构建中的版本也在里面（双写）。
  版本建立这一刻就在写向量的文档（建版本时记下的 early）前几批没进新 collection：重建等它们停下
  （完成、暂停或失败）后再补写，最后删掉新 collection 里库中已不存在的 point。
★ 重建持锁、按文档记进度（cursor）：进程死了由巡检（Rebuilder.recover）续跑，不会卡在 building。
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from atlas_redislock import LockBusy, LockLost, RedisLock
from atlas_tenancy import SystemReason, TenantScope, TenantSweep
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..db.models import IN_PROGRESS, IndexingStatus
from ..runtime import Runtime
from .index_versions import IndexVersions
from .loader import VectorIndex
from .repository import IndexRepository
from .versions import Target, WriteTargets

__all__ = ["Rebuilder"]

logger = logging.getLogger(__name__)

#: 重建锁的 TTL。不是工作时长上限：持有期间看门狗每 TTL/3 续一次，它只决定进程死后锁空悬多久
REBUILD_LOCK_TTL_S = 60.0


class Rebuilder:
    def __init__(self, rt: Runtime, sm: async_sessionmaker[AsyncSession]) -> None:
        self._rt = rt
        self._sm = sm

    @staticmethod
    def lock_key(version_uuid: str | UUID) -> str:
        return f"kb:index_version:{version_uuid}:rebuild"

    async def run_queued(self, version_uuid: str) -> None:
        """worker 的入口：进入索引版本所属的租户再重建（租户从版本这一行取）。不查租户状态。"""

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
        """巡检：处在 building、却没有任务持锁的版本重新投递，从记下的进度续跑。→ 投递了哪些。

        ★ 重复投递无害：多出来的任务拿不到锁就跳过，版本已不在 building 就直接返回。
        """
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
        """后台重建一个版本：持锁跑，进度记在版本上，进程死了由巡检续跑（recover）。"""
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
        """① 建 collection（带全部元数据字段的索引）→ ② 按 id 逐个重写已完成的文档，每个文档记一次
        进度（cursor）→ ③ 版本建立前就在写的文档：还在写就先返回、等巡检；已停下的把写过的补进来
        → ④ 删掉库里已不存在的 point → ready（auto_activate 的直接切换）。

        ★ 其余文档不用管：版本建立之后才开始写向量的，每一批都会写进它（双写）。
        """
        async with self._sm() as s:
            version = await IndexRepository(s).version(vid)
            if version is None or version.status != "building":
                return
            ds_uuid = version.dataset_uuid
            target = WriteTargets.target(version)
            progress = dict(version.progress or {})
            store = await WriteTargets.ensure(s, self._rt, target, ds_uuid)
            await s.commit()
        cursor = int(progress.get("cursor") or 0)
        points = int(progress.get("points") or 0)
        count = int(progress.get("documents") or 0)
        early = [str(u) for u in progress.get("early") or []]
        try:
            # ② 已完成的文档按 id 顺序重写；中途中断从 cursor 之后续上
            while True:
                async with self._sm() as s:
                    batch = await IndexRepository(s).documents_after(ds_uuid, cursor, 50)
                if not batch:
                    break
                # 逐个：一篇一个事务，写完记一次进度，中断了从这一篇之后续上
                for doc_id, doc_uuid in batch:
                    points += await self._rewrite(ds_uuid, doc_uuid, target)
                    cursor, count = doc_id, count + 1
                    early = [u for u in early if u != str(doc_uuid)]
                    if (
                        await self._progress(
                            vid,
                            {
                                "cursor": cursor,
                                "documents": count,
                                "points": points,
                                "early": early,
                            },
                        )
                        != "building"
                    ):  # 构建中被删掉了
                        return
            # ③ 版本建立前就在写的文档
            async with self._sm() as s:
                statuses = await IndexRepository(s).document_statuses([UUID(u) for u in early])
            waiting: list[str] = []
            # 逐个：一篇一个事务重写，和 ② 一样
            for doc_uuid in early:
                status = statuses.get(doc_uuid)
                if status is None:  # 已删
                    continue
                if status in IN_PROGRESS:
                    waiting.append(doc_uuid)
                elif status == IndexingStatus.COMPLETED:  # 在 ② 之后才完成：整篇重写
                    points += await self._rewrite(ds_uuid, UUID(doc_uuid), target)
                else:  # 暂停、失败、排队中：把已写过向量的分段补进来，剩下的续跑时会双写
                    points += await self._rewrite(ds_uuid, UUID(doc_uuid), target, done_only=True)
            early = waiting
            if await self._progress(vid, {"points": points, "early": early}) != "building":
                return
            if early:
                logger.info("索引版本 %s 等 %d 个文档写完再收尾", vid, len(early))
                return
            # ④ 清理：构建期间被删掉的分段 / 文档留下的 point
            async with self._sm() as s:
                valid = await IndexRepository(s).point_ids(ds_uuid)
            orphans = [pid for pid in await store.point_ids() if pid not in valid]
            await store.delete_by_ids(orphans)
        except Exception as exc:
            logger.exception("索引版本构建失败 %s", vid)
            async with self._sm() as s:
                version = await IndexRepository(s).version(vid)
                if version is not None:
                    version.fail(str(exc))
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
    ) -> int:
        """用新版本的模型重写一个文档的向量（只写这个版本）。done_only：只写已写过向量的分段。"""
        async with self._sm() as s:
            ds = await IndexRepository(s).dataset(ds_uuid)
            doc = await IndexRepository(s).document(doc_uuid)
            if ds is None or doc is None:
                return 0
            segments = list(await IndexRepository(s).segments(doc_uuid, done_only=done_only))
            # ★ 只往新版本写，不改分段的状态：done_only 时其余分段还等着入库编排续跑
            statuses = {seg.uuid: seg.status for seg in segments}
            n = await VectorIndex(s, self._rt).index_segments(ds, doc, segments, targets=[target])
            for seg in segments:
                seg.status = statuses[seg.uuid]
            await s.commit()
            return n

    async def _progress(self, vid: UUID, data: dict[str, Any]) -> str | None:
        async with self._sm() as s:
            version = await IndexRepository(s).version(vid)
            if version is None:
                return None
            version.note(**data)
            await s.commit()
            return version.status
