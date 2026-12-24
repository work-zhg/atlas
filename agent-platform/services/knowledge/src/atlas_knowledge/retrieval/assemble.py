"""组装：命中的 point → 给模型的分段，再做多样性（MMR、每文档上限、相邻合并）和截断。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TypedDict
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Document as DocRow
from ..index.keyword import identifiers
from ..index.loader import CHILD_KINDS
from ..ragdoc import Document
from ..segment.repository import SegmentRepository
from .recorder import RetrievalRecorder
from .rerank import cosine
from .target import IndexedDataset

__all__ = ["ResultAssembler", "RetrievedSegment"]


class ChildHit(TypedDict):
    """父子分段里命中的一个子块。"""

    content: str
    score: float
    kind: str


class DocumentVersion(TypedDict):
    is_current: bool
    valid_from: str | None
    valid_to: str | None


class RetrievedSegmentOut(TypedDict):
    dataset_uuid: str
    dataset_name: str
    document_uuid: str
    document_name: str
    segment_uuid: str
    position: int
    content: str
    title_path: list[str]
    score: float
    child_chunks: list[ChildHit]
    source_locator: dict[str, Any] | None
    merged_segments: list[str]
    document_version: DocumentVersion | None
    sub_question: int | None


@dataclass
class RetrievedSegment:
    dataset_uuid: str
    dataset_name: str
    document_uuid: str
    document_name: str
    segment_uuid: str
    position: int
    content: str
    score: float
    child_chunks: list[ChildHit] = field(default_factory=list)
    title_path: list[str] = field(default_factory=list)
    #: 引用定位：{pages, boxes, assets}（DocIR 入库的文档才有）
    source_locator: dict[str, Any] | None = None
    #: 相邻合并进来的其他分段（§7.3）
    merged_segments: list[str] = field(default_factory=list)
    #: 文档版本与时效（§7.5）
    document_version: DocumentVersion | None = None
    #: 相邻合并后的末位置
    position_end: int | None = None
    #: 复合问题时命中的子问题序号
    sub_question: int | None = None

    def as_dict(self) -> RetrievedSegmentOut:
        return {
            "dataset_uuid": self.dataset_uuid,
            "dataset_name": self.dataset_name,
            "document_uuid": self.document_uuid,
            "document_name": self.document_name,
            "segment_uuid": self.segment_uuid,
            "position": self.position,
            "content": self.content,
            "title_path": self.title_path,
            "score": round(self.score, 6),
            "child_chunks": self.child_chunks,
            "source_locator": self.source_locator,
            "merged_segments": self.merged_segments,
            "document_version": self.document_version,
            "sub_question": self.sub_question,
        }


class ResultAssembler:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def assemble(
        self,
        datasets: dict[str, IndexedDataset],
        docs: list[Document],
        cfg: dict[str, Any],
        rec: RetrievalRecorder,
        *,
        query: str,
        record_final: bool = True,
        **labels: Any,
    ) -> list[RetrievedSegment]:
        top_k = cfg["top_k"]
        docs = self._mmr(cfg, docs, rec, **labels)
        with rec.stage("assemble", **labels) as st:
            result = await self._segments(datasets, docs)
            st.set(result)
        result = self._identifier_first(query, result, rec, **labels)
        result = self._per_document(cfg, result, rec, **labels)
        result = self._merge_adjacent(cfg, result, rec, **labels)
        if not record_final:
            return result[:top_k]
        with rec.stage("final", top_k=top_k) as st:
            result = result[:top_k]
            st.set(result)
        return result

    async def _segments(
        self, datasets: dict[str, IndexedDataset], docs: list[Document]
    ) -> list[RetrievedSegment]:
        """point 级候选 → 分段级结果（保持分数顺序）。"""
        seg_ids = list(dict.fromkeys(UUID(d.metadata["segment_uuid"]) for d in docs))
        if not seg_ids:
            return []
        segs = {str(s.uuid): s for s in (await SegmentRepository(self._s).many(seg_ids)).values()}
        doc_ids = {s.document_uuid for s in segs.values()}
        rows = (
            await self._s.execute(
                select(
                    DocRow.uuid, DocRow.name, DocRow.is_current, DocRow.valid_from, DocRow.valid_to
                ).where(DocRow.uuid.in_(doc_ids))
            )
        ).all()
        names = {str(r[0]): r[1] for r in rows}
        versions: dict[str, DocumentVersion] = {
            str(r[0]): {
                "is_current": r[2],
                "valid_from": r[3].isoformat() if r[3] else None,
                "valid_to": r[4].isoformat() if r[4] else None,
            }
            for r in rows
        }
        out: dict[str, RetrievedSegment] = {}
        for d in docs:
            sid = d.metadata["segment_uuid"]
            seg = segs.get(sid)
            if seg is None:
                continue
            score = float(d.metadata["score"])
            item = out.get(sid)
            if item is None:
                ds = datasets[str(seg.dataset_uuid)]
                item = RetrievedSegment(
                    dataset_uuid=str(seg.dataset_uuid),
                    dataset_name=ds.name,
                    document_uuid=str(seg.document_uuid),
                    document_name=names.get(str(seg.document_uuid), ""),
                    segment_uuid=sid,
                    position=seg.position,
                    content=seg.content,
                    score=score,
                    title_path=list(seg.title_path or []),
                    source_locator=seg.source_locator,
                    document_version=versions.get(str(seg.document_uuid)),
                )
                out[sid] = item
            else:
                item.score = max(item.score, score)
            if d.metadata.get("kind") in CHILD_KINDS:
                item.child_chunks.append(
                    {
                        "content": d.metadata.get("raw", d.page_content),
                        "score": round(score, 6),
                        "kind": d.metadata["kind"],
                    }
                )
        await self._s.commit()  # 把连接交还连接池： 之后可能还有一轮（自适应多查询要调模型）
        return sorted(out.values(), key=lambda r: r.score, reverse=True)

    def _mmr(
        self, cfg: dict[str, Any], docs: list[Document], rec: RetrievalRecorder, **labels: Any
    ) -> list[Document]:
        """MMR（§7.3）：按「相关性 − 与已选结果的最大相似度」挑，降低近似重复。
        没有向量的候选只看相关性。"""
        if not cfg["mmr_enable"] or len(docs) < 3:
            return docs
        lam = cfg["mmr_lambda"]
        with rec.stage("diversity", method="mmr", mmr_lambda=lam, **labels) as st:
            top = max(float(d.metadata["score"]) for d in docs) or 1.0
            pool = list(docs)
            picked: list[Document] = []
            while pool:
                best, best_v = None, -1e9
                for d in pool:
                    rel = float(d.metadata["score"]) / top
                    sim = max(
                        (
                            cosine(d.vector, p.vector)
                            for p in picked
                            if d.vector is not None and p.vector is not None
                        ),
                        default=0.0,
                    )
                    v = lam * rel - (1 - lam) * sim
                    if v > best_v:
                        best, best_v = d, v
                assert best is not None
                picked.append(best)
                pool.remove(best)
            st.set(picked)
        return picked

    @staticmethod
    def _identifier_first(
        query: str, result: list[RetrievedSegment], rec: RetrievalRecorder, **labels: Any
    ) -> list[RetrievedSegment]:
        """问题里有编号时，文档名或标题路径里正好是这个编号的排最前（只调顺序，不改分数）。

        号码相近的文档向量分数差不多，正主常排在后面被截掉（多人验证 2026-12-14 #10）。
        """
        codes = set(identifiers(query))
        if not codes or not result:
            return result

        def exact(r: RetrievedSegment) -> bool:
            return bool(codes & set(identifiers(" ".join([r.document_name, *r.title_path]))))

        first = [r for r in result if exact(r)]
        if not first:
            return result
        with rec.stage("identifier_first", codes=",".join(sorted(codes)), **labels) as st:
            result = [*first, *(r for r in result if not exact(r))]
            st.set(result)
        return result

    @staticmethod
    def _per_document(
        cfg: dict[str, Any], result: list[RetrievedSegment], rec: RetrievalRecorder, **labels: Any
    ) -> list[RetrievedSegment]:
        cap = cfg["max_per_document"]
        if not cap:
            return result
        with rec.stage("diversity", method="per_document", max_per_document=cap, **labels) as st:
            count: dict[str, int] = {}
            out = []
            for r in result:
                n = count.get(r.document_uuid, 0)
                if n < cap:
                    out.append(r)
                    count[r.document_uuid] = n + 1
            st.set(out)
        return out

    @staticmethod
    def _merge_adjacent(
        cfg: dict[str, Any], result: list[RetrievedSegment], rec: RetrievalRecorder, **labels: Any
    ) -> list[RetrievedSegment]:
        """同一文档里位置相邻、都命中的分段合并（并到分数高的那个上，正文按位置拼接）。"""
        if not cfg["merge_adjacent"] or len(result) < 2:
            return result
        with rec.stage("diversity", method="merge_adjacent", **labels) as st:
            groups: dict[str, list[RetrievedSegment]] = {}
            for r in result:
                groups.setdefault(r.document_uuid, []).append(r)
            absorbed: set[str] = set()
            for items in groups.values():
                items = sorted(items, key=lambda r: r.position)
                run: list[RetrievedSegment] = []
                for at in [*items, None]:
                    if at is not None and run and at.position == run[-1].position + 1:
                        run.append(at)
                        continue
                    if len(run) > 1:
                        head = max(run, key=lambda x: x.score)
                        head.content = "\n\n".join(x.content for x in run)
                        head.merged_segments = [x.segment_uuid for x in run if x is not head]
                        head.child_chunks = [c for x in run for c in x.child_chunks]
                        head.position, head.position_end = run[0].position, run[-1].position
                        absorbed.update(head.merged_segments)
                    run = [at] if at is not None else []
            out = [r for r in result if r.segment_uuid not in absorbed]
            st.set(out)
        return out
