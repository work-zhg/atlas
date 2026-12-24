"""分段与子块管理（同 Dify SegmentService）。

★ 单个分段的增改删是同步做的（向量化一段只要几十毫秒）；Dify 走异步任务，但对单段来说
  同步更简单，用户改完立刻能在召回测试里看到效果。
★ 父子模式：改父分段内容会按文档的子块规则重新切子块；子块也可以单独增删改。
"""

from __future__ import annotations

import builtins
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..access.permission import DatasetAccess
from ..dataset.events import DatasetDeleted
from ..dataset.metadata import MetadataSchema
from ..dataset.repository import DatasetRepository
from ..db.models import ChildChunk, Document, IndexingStatus, Segment
from ..errors import Conflict, Invalid, NotFound
from ..index.loader import VectorIndex
from ..index.vdb import VectorStore
from ..index.versions import WriteTargets
from ..ragdoc import path_text
from ..runtime import Runtime
from .index_processor import HIERARCHICAL_DEFAULT_RULES
from .repository import SegmentRepository
from .splitter import RecursiveSplitter
from .structure import Parent, StructureChunker, StructureOptions

__all__ = ["SegmentService", "on_dataset_deleted"]


_UNSET = object()


async def on_dataset_deleted(session: AsyncSession, rt: Runtime, ev: DatasetDeleted) -> None:
    """删库：删这个库的子块、分段和处理规则（向量由向量索引删 collection）。"""
    await SegmentRepository(session).purge(ev.dataset.uuid)


class SegmentService:
    def __init__(self, session: AsyncSession, rt: Runtime) -> None:
        self._s = session
        self._rt = rt
        self._repo = SegmentRepository(session)

    def _require_indexed(self, doc: Document) -> None:
        if doc.indexing_status != IndexingStatus.COMPLETED:
            raise Conflict("文档入库完成后才能编辑分段")

    async def get(self, doc: Document, segment_uuid: UUID) -> Segment:
        seg = await self._repo.get(doc.uuid, segment_uuid)
        if seg is None:
            raise NotFound("分段不存在")
        return seg

    async def list(
        self,
        doc: Document,
        *,
        page: int = 1,
        limit: int = 20,
        keyword: str | None = None,
        enabled: bool | None = None,
    ) -> tuple[list[Segment], int, dict[str, list[ChildChunk]]]:
        segs, total = await self._repo.by_document(
            doc.uuid, keyword=keyword, enabled=enabled, page=page, limit=limit
        )
        children: dict[str, list[ChildChunk]] = {}
        if doc.doc_form == "hierarchical_model" and segs:
            found = await self._repo.children([s.uuid for s in segs])
            children = {str(u): cs for u, cs in found.items()}
        return segs, total, children

    async def children(self, seg: Segment) -> builtins.list[ChildChunk]:
        return (await self._repo.children([seg.uuid])).get(seg.uuid, [])

    # ------------------------------------------------------------------ 分段

    async def _child_pieces(
        self, doc: Document, seg: Segment
    ) -> builtins.list[tuple[str, str | None]]:
        """按文档的子块规则重切子块 → [(原文, 建向量前缀)]。

        按标题分段（parent_mode=structure）的文档：父块正文按结构单元重切，前缀用父块的标题路径；
        其余按子块分隔符切，没有前缀。
        """
        rule = await self._repo.rule(doc.process_rule_uuid)
        rules = rule.rules if rule else HIERARCHICAL_DEFAULT_RULES
        sub = (
            rules.get("subchunk_segmentation")
            or HIERARCHICAL_DEFAULT_RULES["subchunk_segmentation"]
        )
        if rules.get("parent_mode") == "structure":
            # 层级上限 0：正文里的标题都当作单元；开头那行就是本小节的标题，不单独成子块
            units = [u for sec in StructureChunker.sections(seg.content, 0) for u in sec.units]
            if units and units[0].kind == "heading":
                units = units[1:]
            path = list(seg.title_path or [])
            parent = Parent(
                path=path, content=seg.content, units=units, unit_paths=[path] * len(units)
            )
            opts = StructureOptions(child_max_length=sub["max_tokens"])
            return [(text, ctx or None) for text, ctx in StructureChunker.children(parent, opts)]
        splitter = RecursiveSplitter(
            chunk_size=sub["max_tokens"],
            chunk_overlap=sub["chunk_overlap"],
            fixed_separator=sub["separator"],
        )
        return [(t.strip(), None) for t in splitter.split_text(seg.content) if t.strip()]

    async def _rebuild_children(self, doc: Document, seg: Segment, actor: str) -> None:
        ids = [c.index_node_id for c in await self.children(seg) if c.index_node_id]
        # 逐个：一个库最多两三个索引版本，各在各的表或分区里
        for store in await self._stores(doc):
            await store.delete_by_ids(ids)
        pieces = await self._child_pieces(doc, seg)
        await self._repo.replace_children(
            seg.uuid,
            [
                ChildChunk(
                    dataset_uuid=seg.dataset_uuid,
                    document_uuid=doc.uuid,
                    segment_uuid=seg.uuid,
                    position=pos,
                    content=text,
                    context=context,
                    word_count=len(text),
                    created_by=actor,
                )
                for pos, (text, context) in enumerate(pieces, start=1)
            ],
        )

    async def _stores(self, doc: Document) -> builtins.list[VectorStore]:
        ds = await DatasetRepository(self._s).get(doc.dataset_uuid)
        assert ds is not None
        return await WriteTargets.stores(self._s, self._rt, ds)

    async def create(self, access: DatasetAccess, doc: Document, content: str) -> Segment:
        access.require_write()
        self._require_indexed(doc)
        content = content.strip()
        if not content:
            raise Invalid("分段内容不能为空")
        pos = await self._repo.last_position(doc.uuid)
        seg = Segment(
            dataset_uuid=doc.dataset_uuid,
            document_uuid=doc.uuid,
            position=pos + 1,
            content=content,
            word_count=len(content),
            status="indexing",
            created_by=access.p.uid,
        )
        await self._repo.add(seg)
        if doc.doc_form == "hierarchical_model":
            await self._rebuild_children(doc, seg, access.p.uid)
        await VectorIndex(self._s, self._rt).index_segments(access.ds, doc, [seg])
        doc.word_count += seg.word_count
        return seg

    async def update(
        self,
        access: DatasetAccess,
        doc: Document,
        seg: Segment,
        *,
        content: str | None = None,
        enabled: bool | None = None,
        metadata: dict[str, Any] | object | None = _UNSET,
    ) -> Segment:
        """metadata：分段级元数据覆盖（§7.2）；None / {} = 去掉覆盖，回到文档的元数据。"""
        access.require_write()
        self._require_indexed(doc)
        if metadata is not _UNSET:
            seg.meta = await MetadataSchema(self._s).normalize(access.ds.uuid, metadata)
            seg.updated_by = access.p.uid
            await self._s.flush()
            await VectorIndex(self._s, self._rt).sync_segment_meta(access.ds, doc, seg)
        if content is not None and content.strip() != seg.content:
            content = content.strip()
            if not content:
                raise Invalid("分段内容不能为空")
            doc.word_count += len(content) - seg.word_count
            seg.content = content
            seg.word_count = len(content)
            seg.updated_by = access.p.uid
            if doc.doc_form == "hierarchical_model":
                await self._rebuild_children(doc, seg, access.p.uid)
            await VectorIndex(self._s, self._rt).index_segments(access.ds, doc, [seg])
        if enabled is not None and enabled != seg.enabled:
            seg.enabled = enabled
            seg.updated_by = access.p.uid
            ids = await VectorIndex(self._s, self._rt).point_ids([seg])
            # 逐个：一个库最多两三个索引版本，各在各的表或分区里
            for store in await WriteTargets.stores(self._s, self._rt, access.ds):
                await store.set_enabled(ids, enabled)
        await self._s.flush()
        return seg

    async def delete(self, access: DatasetAccess, doc: Document, seg: Segment) -> None:
        access.require_write()
        doc.word_count = max(0, doc.word_count - seg.word_count)
        await VectorIndex(self._s, self._rt).remove_segments(access.ds, [seg])
        await self._s.flush()

    # ------------------------------------------------------------------ 子块

    def _require_hierarchical(self, doc: Document) -> None:
        if doc.doc_form != "hierarchical_model":
            raise Invalid("只有父子分段的文档有子块")

    async def _reindex_children(self, access: DatasetAccess, doc: Document, seg: Segment) -> None:
        await self._s.flush()
        await VectorIndex(self._s, self._rt).index_segments(access.ds, doc, [seg])

    async def add_child(
        self, access: DatasetAccess, doc: Document, seg: Segment, content: str
    ) -> ChildChunk:
        access.require_write()
        self._require_hierarchical(doc)
        self._require_indexed(doc)
        content = content.strip()
        if not content:
            raise Invalid("子块内容不能为空")
        pos = await self._repo.last_child_position(seg.uuid)
        child = ChildChunk(
            dataset_uuid=seg.dataset_uuid,
            document_uuid=doc.uuid,
            segment_uuid=seg.uuid,
            position=pos + 1,
            content=content,
            context=path_text(seg.title_path) or None,
            word_count=len(content),
            type="customized",
            created_by=access.p.uid,
        )
        await self._repo.add(child)
        await self._reindex_children(access, doc, seg)
        return child

    async def _child(self, seg: Segment, child_uuid: UUID) -> ChildChunk:
        child = await self._repo.child(seg.uuid, child_uuid)
        if child is None:
            raise NotFound("子块不存在")
        return child

    async def update_child(
        self, access: DatasetAccess, doc: Document, seg: Segment, child_uuid: UUID, content: str
    ) -> ChildChunk:
        access.require_write()
        self._require_hierarchical(doc)
        child = await self._child(seg, child_uuid)
        content = content.strip()
        if not content:
            raise Invalid("子块内容不能为空")
        child.content = content
        child.word_count = len(content)
        child.type = "customized"
        await self._reindex_children(access, doc, seg)
        return child

    async def delete_child(
        self, access: DatasetAccess, doc: Document, seg: Segment, child_uuid: UUID
    ) -> None:
        access.require_write()
        self._require_hierarchical(doc)
        child = await self._child(seg, child_uuid)
        if child.index_node_id:
            # 逐个：一个库最多两三个索引版本，各在各的表或分区里
            for store in await WriteTargets.stores(self._s, self._rt, access.ds):
                await store.delete_by_ids([child.index_node_id])
        await self._repo.delete_child(child)
