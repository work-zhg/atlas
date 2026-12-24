"""库行 → 接口 JSON。字段名对齐 Dify 知识库 API，便于对照。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, NotRequired, TypedDict

from ..dataset.enhancements import Enhancements, normalize_enhancements
from ..db.models import (
    ChildChunk,
    Dataset,
    Document,
    IndexVersion,
    MetadataField,
    ProcessRule,
    QueryLog,
    Segment,
)

__all__ = ["child_out", "dataset_out", "document_out", "query_out", "rule_out", "segment_out"]


def _ts(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


class DatasetOut(TypedDict):
    id: str
    name: str
    description: str
    icon: str
    set_id: str
    visibility: str
    owner_id: str
    embedding_provider: str | None
    embedding_model: str | None
    retrieval_config: dict[str, Any]
    enhancements: Enhancements
    doc_form: str
    latest_process_rule_id: str | None
    created_by: str
    created_at: str | None
    updated_at: str | None
    document_count: int
    word_count: int
    can_admin: NotRequired[bool]
    can_write: NotRequired[bool]
    my_level: NotRequired[str]


def dataset_out(
    ds: Dataset,
    index: IndexVersion | None = None,
    *,
    stats: dict[str, int] | None = None,
    level: str | None = None,
    can_write: bool | None = None,
    can_admin: bool | None = None,
) -> DatasetOut:
    """index：库在用的（active）索引版本，给出向量模型。
    level：当前用户的有效级别（READ / WRITE / OWNER，来自用户中心数据权限）。"""
    out: DatasetOut = {
        "id": str(ds.uuid),
        "name": ds.name,
        "description": ds.description,
        "icon": ds.icon,
        "set_id": str(ds.set_uuid),
        # public 任何人可读；private 按用户中心数据权限
        "visibility": ds.visibility,
        "owner_id": ds.owner_id,
        "embedding_provider": index.embedding_provider if index else None,
        "embedding_model": index.embedding_model if index else None,
        "retrieval_config": ds.retrieval_config,
        "enhancements": normalize_enhancements(ds.enhancements),
        "doc_form": ds.doc_form,
        "latest_process_rule_id": str(ds.latest_process_rule_uuid)
        if ds.latest_process_rule_uuid
        else None,
        "created_by": ds.created_by,
        "created_at": _ts(ds.created_at),
        "updated_at": _ts(ds.updated_at),
        "document_count": (stats or {}).get("document_count", 0),
        "word_count": (stats or {}).get("word_count", 0),
    }
    if level is not None:
        out["my_level"] = level
    if can_write is not None:
        out["can_write"] = can_write
    if can_admin is not None:
        out["can_admin"] = can_admin
    return out


class DocumentOut(TypedDict):
    id: str
    dataset_id: str
    batch: str
    position: int
    name: str
    data_source_type: str
    data_source_info: dict[str, Any]
    doc_form: str
    indexing_status: str
    error: str | None
    enabled: bool
    archived: bool
    available: bool
    parse_report: dict[str, Any] | None
    metadata: dict[str, Any]
    version_group: str | None
    is_current: bool
    valid_from: str | None
    valid_to: str | None
    word_count: int
    segment_count: int
    completed_segments: int
    indexing_latency: float | None
    processing_started_at: str | None
    parsing_completed_at: str | None
    splitting_completed_at: str | None
    completed_at: str | None
    paused_at: str | None
    created_by: str
    created_at: str | None


def document_out(doc: Document, *, segments: tuple[int, int] | None = None) -> DocumentOut:
    total, done = segments or (0, 0)
    return {
        "id": str(doc.uuid),
        "dataset_id": str(doc.dataset_uuid),
        "batch": doc.batch,
        "position": doc.position,
        "name": doc.name,
        "data_source_type": doc.data_source_type,
        "data_source_info": {
            k: v
            for k, v in doc.data_source_info.items()
            if k in ("filename", "size", "mime", "extension")
        },
        "doc_form": doc.doc_form,
        "indexing_status": doc.indexing_status,
        "error": doc.error,
        "enabled": doc.enabled,
        "archived": doc.archived,
        "available": doc.available,
        "parse_report": doc.parse_report,
        "metadata": doc.doc_metadata or {},
        "version_group": str(doc.version_group) if doc.version_group else None,
        "is_current": doc.is_current,
        "valid_from": _ts(doc.valid_from),
        "valid_to": _ts(doc.valid_to),
        "word_count": doc.word_count,
        "segment_count": total,
        "completed_segments": done,
        "indexing_latency": doc.indexing_latency,
        "processing_started_at": _ts(doc.processing_started_at),
        "parsing_completed_at": _ts(doc.parsing_completed_at),
        "splitting_completed_at": _ts(doc.splitting_completed_at),
        "completed_at": _ts(doc.completed_at),
        "paused_at": _ts(doc.paused_at),
        "created_by": doc.created_by,
        "created_at": _ts(doc.created_at),
    }


class RuleOut(TypedDict):
    id: str
    mode: str
    rules: dict[str, Any]


def rule_out(rule: ProcessRule | None) -> RuleOut | None:
    if rule is None:
        return None
    return {"id": str(rule.uuid), "mode": rule.mode, "rules": rule.rules}


class ChildOut(TypedDict):
    id: str
    segment_id: str
    position: int
    content: str
    context: str | None
    word_count: int
    type: str


def child_out(c: ChildChunk) -> ChildOut:
    return {
        "id": str(c.uuid),
        "segment_id": str(c.segment_uuid),
        "position": c.position,
        "content": c.content,
        "context": c.context,
        "word_count": c.word_count,
        "type": c.type,
    }


class SegmentOut(TypedDict):
    id: str
    document_id: str
    position: int
    content: str
    title_path: list[str]
    source_locator: dict[str, Any] | None
    context: str | None
    metadata: dict[str, Any]
    word_count: int
    hit_count: int
    enabled: bool
    status: str
    error: str | None
    created_by: str
    updated_by: str | None
    created_at: str | None
    updated_at: str | None
    child_chunks: NotRequired[list[ChildOut]]


def segment_out(
    seg: Segment, children: list[ChildChunk] | None = None, *, hit_count: int = 0
) -> SegmentOut:
    """hit_count：被检索命中的次数（从检索记录汇总，KnowledgeRetrieval.hit_counts）。"""
    out: SegmentOut = {
        "id": str(seg.uuid),
        "document_id": str(seg.document_uuid),
        "position": seg.position,
        "content": seg.content,
        "title_path": seg.title_path or [],
        "source_locator": seg.source_locator,
        "context": seg.context,
        "metadata": seg.meta or {},
        "word_count": seg.word_count,
        "hit_count": hit_count,
        "enabled": seg.enabled,
        "status": seg.status,
        "error": seg.error,
        "created_by": seg.created_by,
        "updated_by": seg.updated_by,
        "created_at": _ts(seg.created_at),
        "updated_at": _ts(seg.updated_at),
    }
    if children is not None:
        out["child_chunks"] = [child_out(c) for c in children]
    return out


class QueryOut(TypedDict):
    id: str
    query: str
    source: str
    source_ref: str | None
    hits: int
    retrieval_id: str | None
    created_by: str
    created_at: str | None


class FoundDocumentOut(DocumentOut):
    """跨库找到的一份文档：带上它在哪个库。"""

    dataset_name: str


def query_out(q: QueryLog) -> QueryOut:
    return {
        "id": str(q.uuid),
        "query": q.query,
        "source": q.source,
        "source_ref": q.source_ref,
        "hits": q.hits,
        "retrieval_id": str(q.retrieval_uuid) if q.retrieval_uuid else None,
        "created_by": q.created_by,
        "created_at": _ts(q.created_at),
    }


class IndexVersionOut(TypedDict):
    id: str
    version: int
    embedding_provider: str
    embedding_model: str
    embedding_dim: int
    status: str
    auto_activate: bool
    progress: dict[str, Any] | None
    error: str | None
    created_by: str
    created_at: str | None
    activated_at: str | None


def index_version_out(v: IndexVersion) -> IndexVersionOut:
    return {
        "id": str(v.uuid),
        "version": v.version,
        "embedding_provider": v.embedding_provider,
        "embedding_model": v.embedding_model,
        "embedding_dim": v.embedding_dim,
        "status": v.status,
        "auto_activate": v.auto_activate,
        "progress": v.progress,
        "error": v.error,
        "created_by": v.created_by,
        "created_at": _ts(v.created_at),
        "activated_at": _ts(v.activated_at),
    }


class MetadataFieldOut(TypedDict):
    #: 内置字段没有编号
    id: str | None
    name: str
    type: str
    description: str
    options: list[str]
    multi: bool
    llm_extract: bool
    builtin: bool


def metadata_field_out(f: MetadataField) -> MetadataFieldOut:
    return {
        "id": str(f.uuid),
        "name": f.name,
        "type": f.type,
        "description": f.description,
        "options": f.options or [],
        "multi": f.multi,
        "llm_extract": f.llm_extract,
        "builtin": False,
    }
