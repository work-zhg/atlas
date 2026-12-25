from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import UTC
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import ChildChunk, Dataset, Document, Segment
from ..ragdoc import path_text, text_hash
from ..runtime import Runtime
from .embed_cache import CachedEmbedder
from .keyword import KEYWORDS_PAYLOAD, Bm25Encoder, rerank_keywords
from .vdb import Hit, VectorPoint
from .versions import Target, WriteTargets

__all__ = [
    "CHILD_KINDS",
    "EXTRA_ENTRY_TYPES",
    "PointPayload",
    "VectorIndex",
    "embed_text",
    "point_texts",
    "segment_prefix",
]

EXTRA_ENTRY_TYPES = frozenset({"summary"})
CHILD_KINDS = frozenset({"child", "summary"})


def embed_text(content: str, prefix: str | None) -> str:
    return f"{prefix}\n{content}" if prefix else content


def segment_prefix(seg: Segment) -> str:
    return seg.context if seg.context is not None else path_text(seg.title_path)


class PointPayload:
    @staticmethod
    def kind(child: ChildChunk | None) -> str:
        if child is None:
            return "segment"
        return "summary" if child.type == "summary" else "child"

    @staticmethod
    def document_part(doc: Document) -> dict[str, Any]:
        ext = (doc.data_source_info or {}).get("extension") or doc.name.rsplit(".", 1)[-1]
        builtin = {
            "doc_type": str(ext).lower().lstrip("."),
            "author": doc.created_by,
            "uploaded_at": doc.created_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            if doc.created_at
            else None,
        }
        return {
            "doc_ok": doc.available,
            "meta": {**{k: v for k, v in builtin.items() if v}, **(doc.doc_metadata or {})},
            "is_current": bool(doc.is_current),
            "valid_from": doc.valid_from.timestamp() if doc.valid_from else None,
            "valid_to": doc.valid_to.timestamp() if doc.valid_to else None,
        }

    @staticmethod
    def meta(shared: dict[str, Any], seg: Segment) -> dict[str, Any]:
        return {**shared["meta"], **(seg.meta or {})}

    @staticmethod
    def of(
        shared: dict[str, Any],
        seg: Segment,
        child: ChildChunk | None,
        *,
        ds: Dataset,
        keywords: list[str],
    ) -> dict[str, Any]:
        return {
            **{k: v for k, v in shared.items() if v is not None},
            "meta": PointPayload.meta(shared, seg),
            "kind": PointPayload.kind(child),
            "segment_uuid": str(seg.uuid),
            "document_uuid": str(seg.document_uuid),
            "dataset_uuid": str(ds.uuid),
            "enabled": seg.enabled,
            KEYWORDS_PAYLOAD: keywords,
        }


class VectorIndex:
    def __init__(self, session: AsyncSession, rt: Runtime) -> None:
        self._s = session
        self._rt = rt

    async def sync_documents(self, ds: Dataset, docs: Sequence[Document]) -> None:
        if not docs:
            return
        shared = {doc.uuid: PointPayload.document_part(doc) for doc in docs}
        overridden = (
            await self._s.scalars(
                select(Segment).where(
                    Segment.document_uuid.in_(list(shared)), Segment.meta.is_not(None)
                )
            )
        ).all()
        metas = await self._segment_metas(shared, overridden)
        # 逐个：一个库最多两三个索引版本，各在各的表或分区里
        for store in await WriteTargets.stores(self._s, self._rt, ds):
            await store.set_doc_payloads({str(u): payload for u, payload in shared.items()})
            await store.set_payloads(metas)

    async def sync_segment_meta(self, ds: Dataset, doc: Document, seg: Segment) -> None:
        metas = await self._segment_metas({doc.uuid: PointPayload.document_part(doc)}, [seg])
        # 逐个：一个库最多两三个索引版本，各在各的表或分区里
        for store in await WriteTargets.stores(self._s, self._rt, ds):
            await store.set_payloads(metas)

    async def index_segments(
        self,
        ds: Dataset,
        doc: Document,
        segments: Sequence[Segment],
        *,
        targets: list[Target] | None = None,
    ) -> int:
        if not segments:
            return 0
        units: list[tuple[str, str, Segment, ChildChunk | None]] = []
        children = await self._children(segments)
        if doc.doc_form == "hierarchical_model":
            for seg in segments:
                for child in children.get(str(seg.uuid), []):
                    units.append(
                        (str(child.uuid), embed_text(child.content, child.context), seg, child)
                    )
        else:
            units = [
                (str(seg.uuid), embed_text(seg.content, segment_prefix(seg)), seg, None)
                for seg in segments
            ]
            for seg in segments:
                for child in children.get(str(seg.uuid), []):
                    if child.type in EXTRA_ENTRY_TYPES:
                        units.append(
                            (str(child.uuid), embed_text(child.content, child.context), seg, child)
                        )

        texts = [u[1] for u in units]
        shared = PointPayload.document_part(doc)
        sparse, keywords = (
            await asyncio.to_thread(
                lambda: (
                    [Bm25Encoder.document(t) for t in texts],
                    [rerank_keywords(t) for t in texts],
                )
            )
            if texts
            else ([], [])
        )
        written = 0
        # 逐个：一个库最多两三个索引版本，各在各的表或分区里，向量模型也不同
        for target in targets if targets is not None else await WriteTargets.of(self._s, ds):
            store = await WriteTargets.ensure(self._s, self._rt, target, ds.uuid)
            if not texts:
                continue
            embedder = await self._embedder(target)
            dense = await embedder.embed_documents(
                self._s, texts, batch=self._rt.settings.embedding_batch
            )
            written += len(texts)
            await store.add(
                [
                    VectorPoint(
                        id=pid,
                        dense=vec,
                        sparse_indices=sp[0],
                        sparse_values=sp[1],
                        payload=PointPayload.of(shared, seg, child, ds=ds, keywords=kw),
                    )
                    for (pid, _, seg, child), vec, sp, kw in zip(
                        units, dense, sparse, keywords, strict=True
                    )
                ]
            )
        for pid, text, _seg, written_child in units:
            if written_child is not None:
                written_child.index_node_id = pid
                written_child.index_node_hash = text_hash(text)
        for seg in segments:
            if doc.doc_form != "hierarchical_model":
                seg.index_node_id = str(seg.uuid)
                seg.index_node_hash = text_hash(embed_text(seg.content, segment_prefix(seg)))
            seg.status = "completed"
            seg.error = None
        return written

    async def remove_segments(self, ds: Dataset, segments: Sequence[Segment]) -> None:
        if not segments:
            return
        ids = await self.point_ids(segments)
        # 逐个：一个库最多两三个索引版本，各在各的表或分区里
        for store in await WriteTargets.stores(self._s, self._rt, ds):
            await store.delete_by_ids(ids)
        seg_ids = [s.uuid for s in segments]
        await self._s.execute(delete(ChildChunk).where(ChildChunk.segment_uuid.in_(seg_ids)))
        await self._s.execute(delete(Segment).where(Segment.uuid.in_(seg_ids)))

    async def point_ids(self, segments: Sequence[Segment]) -> list[str]:
        return [pid for ids in (await self._points_of(segments)).values() for pid in ids]

    async def _segment_metas(
        self, shared: dict[UUID, dict[str, Any]], segments: Sequence[Segment]
    ) -> dict[str, dict[str, Any]]:
        points = await self._points_of(segments)
        return {
            pid: {"meta": PointPayload.meta(shared[seg.document_uuid], seg)}
            for seg in segments
            for pid in points[seg.uuid]
        }

    async def _points_of(self, segments: Sequence[Segment]) -> dict[UUID, list[str]]:
        out = {s.uuid: [s.index_node_id] if s.index_node_id else [] for s in segments}
        for children in (await self._children(segments)).values():
            for c in children:
                if c.index_node_id:
                    out[c.segment_uuid].append(c.index_node_id)
        return out

    async def _children(self, segments: Sequence[Segment]) -> dict[str, list[ChildChunk]]:
        if not segments:
            return {}
        rows = await self._s.scalars(
            select(ChildChunk)
            .where(ChildChunk.segment_uuid.in_([s.uuid for s in segments]))
            .order_by(ChildChunk.position)
        )
        out: dict[str, list[ChildChunk]] = {}
        for c in rows.all():
            out.setdefault(str(c.segment_uuid), []).append(c)
        return out

    async def _embedder(self, target: Target) -> CachedEmbedder:
        model = await asyncio.to_thread(self._rt.registry.embedding, target.provider, target.model)
        if model.dim != target.dim:
            raise RuntimeError(
                f"向量模型 {target.provider}/{target.model} 的维度是 {model.dim}，"
                f"索引记录的是 {target.dim}"
            )
        return CachedEmbedder(
            model, redis=self._rt.redis, query_ttl_s=self._rt.settings.query_embedding_ttl_s
        )


async def point_texts(session: AsyncSession, hits: Sequence[Hit]) -> dict[str, tuple[str, str]]:
    child_ids = [UUID(h.id) for h in hits if h.payload.get("kind") in CHILD_KINDS]
    seg_ids = [UUID(h.id) for h in hits if h.payload.get("kind") not in CHILD_KINDS]
    out: dict[str, tuple[str, str]] = {}
    if child_ids:
        rows = await session.execute(
            select(ChildChunk.uuid, ChildChunk.content, ChildChunk.context).where(
                ChildChunk.uuid.in_(child_ids)
            )
        )
        out.update({str(u): (c, embed_text(c, ctx)) for u, c, ctx in rows.all()})
    if seg_ids:
        rows = await session.execute(
            select(Segment.uuid, Segment.content, Segment.title_path, Segment.context).where(
                Segment.uuid.in_(seg_ids)
            )
        )
        out.update(
            {
                str(u): (c, embed_text(c, ctx if ctx is not None else path_text(p)))
                for u, c, p, ctx in rows.all()
            }
        )
    return out
