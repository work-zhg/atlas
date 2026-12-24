"""入库编排（参考 Dify services/knowledge/indexing/execution.py 与 adapters/execution.py）。

    ① extract    读对象存储里的原文件 → 解析                           status=parsing
    ② transform  清洗 + 分段（父子模式带子块）                          status=splitting
    ③ save       分段写库（先清掉这份文档的旧分段与向量）
    ④ load       按批向量化 + 写 Qdrant                                 status=indexing
    ⑤ complete   记录字数、耗时                                         status=completed

★ 每个阶段、每一批之前检查 Redis 暂停标记 kb:doc:{uuid}:paused（同 Dify document_{id}_is_paused）。
★ 恢复：分段已经写库（splitting_completed_at 有值）就跳过 ①②③，只把未完成的分段继续 load ——
  大文件中途失败或被暂停，不必重新解析。
★ 不设到点结束的超时（Atlas 原则）：慢就慢，用暂停 / 删除控制。
★ 每个阶段一个短事务：状态变化要让 API 立刻看得到。
★ 进程被杀（部署、OOM）：锁一个 TTL 内自然释放，文档停在中间状态 —— 由巡检 StallSweeper
  重新投递，从已完成的阶段之后续跑。不靠 Celery 重新投递：整个 Pod 被杀时，消息要等
  visibility_timeout（7 天）才回到队列。
★ 多租户：任务消息里只有文档 id，租户从文档这一行取（run_queued），进入它再入库；租户删除后
  就查不到了。不查租户状态：停用不会叫停在跑、在排的入库（设计接受的代价）。
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from atlas_redislock import LockBusy, LockLost, RedisLock
from atlas_tenancy import SystemReason, TenantScope, TenantSweep
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..dataset.enhancements import normalize_enhancements
from ..dataset.repository import DatasetRepository
from ..db.models import (
    ChildChunk,
    Dataset,
    Document,
    IndexingStatus,
    Segment,
)
from ..index.index_versions import IndexVersions
from ..index.loader import VectorIndex
from ..index.versions import WriteTargets
from ..parse import ParserRouter
from ..parse.docir import DocIR
from ..ragdoc import Document as RagDocument
from ..runtime import Runtime
from ..segment import index_processor
from ..segment.enhance import Enhancer
from ..segment.repository import SegmentRepository
from ..telemetry import tracer
from .limits import CONTEXTUAL_DOC_CHARS, LLM_CONCURRENCY
from .repository import DocumentRepository

__all__ = ["DocumentPaused", "IngestionGuard", "IngestionPipeline", "StallSweeper", "Supersession"]

logger = logging.getLogger(__name__)

_LOAD_BATCH = 64
#: 入库锁的 TTL。不是工作时长上限：持有期间看门狗每 TTL/3 续一次，它只决定进程死后锁空悬多久
LOCK_TTL_S = 60.0


class IngestionGuard:
    """同一个文档同时只有一个入库任务（Redis 锁），和「停下」的标记：每个阶段、每一批之前看它。"""

    @staticmethod
    def lock_key(document_uuid: str | UUID) -> str:
        return f"kb:doc:{document_uuid}:indexing"

    @staticmethod
    def pause_key(document_uuid: str | UUID) -> str:
        return f"kb:doc:{document_uuid}:paused"

    @staticmethod
    async def paused(redis: Any, document_uuid: str | UUID) -> bool:
        return bool(
            redis is not None and await redis.exists(IngestionGuard.pause_key(document_uuid))
        )

    @staticmethod
    async def pause(redis: Any, document_uuids: Sequence[UUID], *, ttl_s: int) -> None:
        """删文档用：正在跑的入库任务看到暂停标记会停下，看到文档没了会直接退出。标记到点自己消失。"""
        if not document_uuids:
            return
        async with redis.pipeline(transaction=False) as pipe:
            for doc_uuid in document_uuids:
                pipe.set(IngestionGuard.pause_key(doc_uuid), "1", ex=ttl_s)
            await pipe.execute()


class DocumentPaused(Exception):
    pass


class StallSweeper:
    """入库巡检：进程被杀后停在中间状态的文档重新投递（定时任务 jobs.IngestSweep 每分钟跑一次）。"""

    def __init__(self, rt: Runtime, sm: async_sessionmaker[AsyncSession]) -> None:
        self._rt = rt
        self._sm = sm

    async def recover(self) -> list[str]:
        """巡检：处在入库中间状态、却没有任务持锁的文档重新投递，返回它们的 uuid。

        ★ 不看 waiting：排队中的文档本来就没有锁，重复投递只会在队列里堆消息。
        ★ 多个实例同时巡检、或刚好赶上任务结束，都只会多投一次：多出来的任务拿不到锁就跳过，
          已完成的文档直接返回。
        """
        redis = self._rt.redis
        if redis is None:
            return []
        # 跨租户巡检：系统范围里只取文档 id；投递出去的任务再按文档行进入各自的租户。
        # 不查租户状态（不知道它）：停用的租户在跑的照常做完
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sm() as s:
                rows = await DocumentRepository(s).in_progress()
        if not rows:
            return []
        locks = await redis.mget([IngestionGuard.lock_key(u) for u in rows])
        stalled = [str(u) for u, holder in zip(rows, locks, strict=True) if holder is None]
        if stalled:
            logger.warning("%d 个文档的入库任务已中断，重新投递：%s", len(stalled), stalled)
            for doc_uuid in stalled:
                self._rt.dispatcher.indexing(doc_uuid)
        return stalled


class Supersession:
    """文档的版本：新版本入库完成后取代同组的旧版本。"""

    @staticmethod
    async def supersede(s: AsyncSession, docs: Sequence[Document]) -> list[Document]:
        """新版本入库完成：各自同组的其他当前版本被取代（§7.5）。→ 被取代的旧版本。
        docs 里一个版本组只有一份。

        旧版本的失效时间截止到新版本生效（没有生效时间就是现在）—— 按时间点（as_of）检索时，
        时间点落在哪个版本的生效区间就返回哪个版本。
        """
        newest = {d.version_group: d for d in docs if d.version_group is not None and d.is_current}
        if not newest:
            return []
        olds = await DocumentRepository(s).current_in_groups(
            newest, exclude=[d.uuid for d in newest.values()]
        )
        if not olds:
            return []
        now = utcnow()
        for old in olds:
            if old.version_group is None:
                continue
            doc = newest[old.version_group]
            # 新版本从切换时刻起生效：按切换之前的时间点检索只看到旧版本
            doc.valid_from = doc.valid_from or now
            old.is_current = False
            if old.valid_to is None or old.valid_to > doc.valid_from:
                old.valid_to = doc.valid_from
        await s.flush()
        return olds


class IngestionPipeline:
    def __init__(self, rt: Runtime, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._rt = rt
        self._sm = sessionmaker

    async def run_queued(self, document_uuid: str) -> None:
        """worker 的入口：进入文档所属的租户再入库（租户从文档行取，不认任何自称的）。

        已删的文档查不到，直接跳过。不查租户状态（不知道它）：租户停用后在跑、在排的照常做完。
        """
        wanted = UUID(str(document_uuid))

        async def fetch() -> list[tuple[UUID, UUID]]:
            async with self._sm() as s:
                return await DocumentRepository(s).tenant_of(wanted)

        async def handle(doc_uuid: UUID) -> None:
            await self.run(doc_uuid)

        await TenantSweep.each(fetch, handle)

    async def _check_pause(self, doc_uuid: UUID) -> None:
        if await IngestionGuard.paused(self._rt.redis, doc_uuid):
            raise DocumentPaused(str(doc_uuid))

    async def _set(self, doc_uuid: UUID, **values: Any) -> None:
        async with self._sm() as s:
            await DocumentRepository(s).set(doc_uuid, values)
            await s.commit()

    async def run(self, document_uuid: str | UUID) -> None:
        doc_uuid = UUID(str(document_uuid))
        redis = self._rt.redis
        if redis is None:
            await self._guarded(doc_uuid)
            return
        # ★ 同一文档同时只有一个入库任务。短 TTL + 看门狗续租，放锁校验 owner：
        #   不会删掉别人后来拿到的锁
        try:
            async with RedisLock(redis, IngestionGuard.lock_key(doc_uuid), ttl_s=LOCK_TTL_S).hold():
                await self._guarded(doc_uuid)
        except LockBusy:
            logger.info("文档 %s 已有入库任务在跑，跳过", doc_uuid)
        except LockLost:
            # 不改状态：锁可能已在接手的任务手里；没人接手时由巡检重新投递
            logger.warning("文档 %s 入库中途失去锁，已中断", doc_uuid)

    async def _guarded(self, doc_uuid: UUID) -> None:
        try:
            # ★ 入库是独立链路（任务经 Celery 异步投递，不挂在上传请求下）；按文档 id 查
            with tracer().start_as_current_span("knowledge.ingest") as span:
                span.set_attribute("knowledge.document_uuid", str(doc_uuid))
                await self._run(doc_uuid)
        except DocumentPaused:
            logger.info("文档 %s 已暂停", doc_uuid)
            await self._set(doc_uuid, indexing_status=IndexingStatus.PAUSED, paused_at=utcnow())
        except Exception as exc:
            logger.exception("文档 %s 入库失败", doc_uuid)
            await self._set(doc_uuid, indexing_status=IndexingStatus.ERROR, error=str(exc)[:2000])

    async def _run(self, doc_uuid: UUID) -> None:
        async with self._sm() as s:
            doc = await DocumentRepository(s).get(doc_uuid)
            if doc is None:
                logger.info("文档 %s 已删除，跳过入库", doc_uuid)
                return
            if doc.indexing_status == IndexingStatus.COMPLETED:
                return
            ds = await DatasetRepository(s).get(doc.dataset_uuid)
            rule = await SegmentRepository(s).rule(doc.process_rule_uuid)
            if ds is None or rule is None:
                raise RuntimeError("知识库或处理规则不存在")
            resume = doc.splitting_completed_at is not None
            started = time.monotonic()
            if doc.processing_started_at is None:
                doc.processing_started_at = utcnow()
            doc.error = None
            doc.paused_at = None
            await s.commit()

        if not resume:
            await self._check_pause(doc_uuid)
            await self._set(doc_uuid, indexing_status=IndexingStatus.PARSING)
            with tracer().start_as_current_span("knowledge.ingest.parse") as span:
                ir = await self._extract(doc, rule.rules.get("parser") or "auto")
                span.set_attribute("knowledge.parser", str(ir.meta.get("parser", "")))
                span.set_attribute("knowledge.blocks", len(ir.blocks))
                span.set_attribute("knowledge.images", len(ir.images))
                docir_key = await self._store_docir(ds, doc, ir)
            # ★ 解析质量有问题（扫描页、乱码）只记进解析报告，控制台标出警告；不卡检索：
            #   不做 OCR 时人看了也只能放行或删掉，卡住反倒让文档在检索里悄悄消失
            await self._set(
                doc_uuid,
                indexing_status=IndexingStatus.SPLITTING,
                parsing_completed_at=utcnow(),
                parse_report=ir.report or None,
                docir_key=docir_key,
            )

            await self._check_pause(doc_uuid)
            with tracer().start_as_current_span("knowledge.ingest.split") as span:
                span.set_attribute("knowledge.doc_form", doc.doc_form)
                # 语义分段用库在用的（active 版本的）向量模型
                async with self._sm() as s:
                    active = await IndexVersions.active(s, ds.uuid)
                embedder = await asyncio.to_thread(
                    self._rt.registry.embedding, active.embedding_provider, active.embedding_model
                )
                nodes = await asyncio.to_thread(
                    index_processor.Chunker.transform,
                    ir,
                    doc_form=doc.doc_form,
                    rules=rule.rules,
                    embed=embedder.embed_documents,
                    doc_title=index_processor.doc_title_of(ir, doc.name),
                )
                span.set_attribute("knowledge.segments", len(nodes))
                span.set_attribute(
                    "knowledge.child_chunks", sum(len(n.children or []) for n in nodes)
                )
            if not nodes:
                raise RuntimeError("没有解析出任何文本内容")
            doc_chars, concurrency = await self._rt.config.get_many(
                CONTEXTUAL_DOC_CHARS, LLM_CONCURRENCY
            )
            with tracer().start_as_current_span("knowledge.ingest.enhance") as span:
                stats = await Enhancer.enhance(
                    nodes,
                    full_text=ir.plain_text(),
                    tables=Enhancer.tables(ir),
                    cfg=normalize_enhancements(ds.enhancements),
                    llm=self._rt.llm,
                    cache=self._rt.enhance_cache,
                    doc_chars=max(1, doc_chars),
                    concurrency=max(1, concurrency),
                )
                Enhancer.apply_context(nodes)
                span.set_attributes(
                    {
                        "knowledge.enhance.contextual": stats["contextual"],
                        "knowledge.enhance.table_summaries": stats["table_summaries"],
                        "knowledge.enhance.failed": stats["failed"],
                    }
                )
            if any(stats.values()):
                await self._set(doc_uuid, parse_report={**(ir.report or {}), "enhance": stats})
            with tracer().start_as_current_span("knowledge.ingest.save"):
                await self._save(doc, nodes)

        await self._set(doc_uuid, indexing_status=IndexingStatus.INDEXING)
        with tracer().start_as_current_span("knowledge.ingest.load") as span:
            span.set_attribute("knowledge.resume", resume)
            await self._load(ds, doc_uuid)

        async with self._sm() as s:
            word_count = await SegmentRepository(s).word_count(doc_uuid)
            doc2 = await DocumentRepository(s).get(doc_uuid)
            if doc2 is None:
                return
            doc2.indexing_status = IndexingStatus.COMPLETED
            doc2.completed_at = utcnow()
            doc2.word_count = word_count
            doc2.indexing_latency = round(time.monotonic() - started, 3)
            await s.commit()
            olds = await Supersession.supersede(s, [doc2])
            # ★ 完成时按文档再同步一次文档级字段：入库中途改 ACL、元数据、启用状态，和正在写的
            #   那一批会竞态，个别 point 留着旧值；按文档整体覆盖一次就收敛了
            await VectorIndex(s, self._rt).sync_documents(ds, [*olds, doc2])
            await s.commit()

    async def _extract(self, doc: Document, parser: str = "auto") -> DocIR:
        info = doc.data_source_info
        if doc.data_source_type != "upload_file":
            raise RuntimeError(f"暂不支持的数据源：{doc.data_source_type}")
        data = await asyncio.to_thread(self._rt.storage.get, info["object_key"])
        return await asyncio.to_thread(
            ParserRouter.parse, info.get("filename") or doc.name, data, parser
        )

    async def _store_docir(self, ds: Dataset, doc: Document, ir: DocIR) -> str:
        """图片写对象存储（块上填 asset），再把 DocIR 存下来（解析预览、换分段规则时复用）。

        ★ 与原文件同一前缀（{库的目录}/{文档}/）：删文档时一并清掉。
        """
        base = f"{ds.storage_prefix}/{doc.uuid}"
        storage = self._rt.storage
        for block in ir.blocks:
            image_id = block.attrs.get("image_id")
            if block.type != "image" or not image_id or image_id not in ir.images:
                continue
            data, mime = ir.images[image_id]
            ext = {"image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}.get(mime, "png")
            key = f"{base}/assets/{image_id}.{ext}"
            await asyncio.to_thread(storage.put, key, data, mime)
            block.asset = key
        key = f"{base}/docir.json"
        body = json.dumps(ir.to_json(), ensure_ascii=False).encode("utf-8")
        await asyncio.to_thread(storage.put, key, body, "application/json")
        return key

    async def _save(self, doc: Document, nodes: list[RagDocument]) -> None:
        """清掉旧分段与旧向量，写新分段。一个事务。"""
        async with self._sm() as s:
            ds = await DatasetRepository(s).get(doc.dataset_uuid)
            assert ds is not None
            # 逐个：一个库最多两三个索引版本，各在各的表或分区里
            for store in await WriteTargets.stores(s, self._rt, ds):
                await store.delete_by_documents([str(doc.uuid)])
            rows: list[tuple[Segment, list[ChildChunk]]] = []
            for pos, node in enumerate(nodes, start=1):
                seg = Segment(
                    uuid=UUID(node.metadata["doc_id"]),
                    dataset_uuid=doc.dataset_uuid,
                    document_uuid=doc.uuid,
                    position=pos,
                    content=node.page_content,
                    title_path=node.metadata.get("title_path") or None,
                    source_locator=node.metadata.get("source_locator") or None,
                    context=node.metadata.get("context") or None,
                    word_count=len(node.page_content),
                    status="waiting",
                    created_by=doc.created_by,
                )
                children = [
                    ChildChunk(
                        uuid=UUID(child.metadata["doc_id"]),
                        dataset_uuid=doc.dataset_uuid,
                        document_uuid=doc.uuid,
                        segment_uuid=seg.uuid,
                        position=cpos,
                        content=child.page_content,
                        context=child.metadata.get("context") or None,
                        type=child.metadata.get("type") or "automatic",
                        word_count=len(child.page_content),
                        created_by=doc.created_by,
                    )
                    for cpos, child in enumerate(node.children or [], start=1)
                ]
                rows.append((seg, children))
            await SegmentRepository(s).replace(doc.uuid, rows)
            d = await DocumentRepository(s).get(doc.uuid)
            if d is not None:
                d.splitting_completed_at = utcnow()
            await s.commit()

    async def _load(self, ds: Dataset, doc_uuid: UUID) -> None:
        while True:
            await self._check_pause(doc_uuid)
            async with self._sm() as s:
                doc = await DocumentRepository(s).get(doc_uuid)
                if doc is None:
                    return
                batch = await SegmentRepository(s).unindexed(doc_uuid, _LOAD_BATCH)
                if not batch:
                    return
                with tracer().start_as_current_span("knowledge.ingest.load_batch") as span:
                    span.set_attribute("knowledge.segments", len(batch))
                    await VectorIndex(s, self._rt).index_segments(ds, doc, batch)
                await s.commit()
