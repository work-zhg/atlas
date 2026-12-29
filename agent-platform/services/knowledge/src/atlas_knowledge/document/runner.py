from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from atlas_base import dump_text, said, utcnow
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
from ..i18n import t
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
LOCK_TTL_S = 60.0


class IngestionGuard:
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
        if not document_uuids:
            return
        async with redis.pipeline(transaction=False) as pipe:
            for doc_uuid in document_uuids:
                pipe.set(IngestionGuard.pause_key(doc_uuid), "1", ex=ttl_s)
            await pipe.execute()


class DocumentPaused(Exception):
    pass


class StallSweeper:
    def __init__(self, rt: Runtime, sm: async_sessionmaker[AsyncSession]) -> None:
        self._rt = rt
        self._sm = sm

    async def recover(self) -> list[str]:
        redis = self._rt.redis
        if redis is None:
            return []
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
    @staticmethod
    async def supersede(s: AsyncSession, docs: Sequence[Document]) -> list[Document]:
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
        try:
            async with RedisLock(redis, IngestionGuard.lock_key(doc_uuid), ttl_s=LOCK_TTL_S).hold():
                await self._guarded(doc_uuid)
        except LockBusy:
            logger.info("文档 %s 已有入库任务在跑，跳过", doc_uuid)
        except LockLost:
            logger.warning("文档 %s 入库中途失去锁，已中断", doc_uuid)

    async def _guarded(self, doc_uuid: UUID) -> None:
        try:
            with tracer().start_as_current_span("knowledge.ingest") as span:
                span.set_attribute("knowledge.document_uuid", str(doc_uuid))
                await self._run(doc_uuid)
        except DocumentPaused:
            logger.info("文档 %s 已暂停", doc_uuid)
            await self._set(doc_uuid, indexing_status=IndexingStatus.PAUSED, paused_at=utcnow())
        except Exception as exc:
            logger.exception("文档 %s 入库失败", doc_uuid)
            words = said(exc)
            await self._set(
                doc_uuid,
                indexing_status=IndexingStatus.ERROR,
                error=words[:2000],
                error_text=dump_text(words),
            )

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
                raise RuntimeError(t("ingest.noRule"))
            resume = doc.splitting_completed_at is not None
            started = time.monotonic()
            if doc.processing_started_at is None:
                doc.processing_started_at = utcnow()
            doc.problem = None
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
                raise RuntimeError(t("ingest.noText"))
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
            await VectorIndex(s, self._rt).sync_documents(ds, [*olds, doc2])
            await s.commit()

    async def _extract(self, doc: Document, parser: str = "auto") -> DocIR:
        info = doc.data_source_info
        if doc.data_source_type != "upload_file":
            raise RuntimeError(t("ingest.badSource", source=doc.data_source_type))
        data = await asyncio.to_thread(self._rt.storage.get, info["object_key"])
        return await asyncio.to_thread(
            ParserRouter.parse, info.get("filename") or doc.name, data, parser
        )

    async def _store_docir(self, ds: Dataset, doc: Document, ir: DocIR) -> str:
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
