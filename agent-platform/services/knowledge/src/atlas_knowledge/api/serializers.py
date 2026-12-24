"""库行 → 接口 JSON。字段名对齐 Dify 知识库 API，便于对照。"""

from __future__ import annotations

from typing import Annotated, Any, NotRequired, TypedDict, cast

from atlas_base import iso
from atlas_ucclient import Level, LevelName
from pydantic import SkipValidation

from ..dataset.enhancements import Enhancements, normalize_enhancements
from ..dataset.retrieval_config import RetrievalSettings, RetrievalSettingsOut
from ..db.models import (
    ChildChunk,
    ChildSource,
    Dataset,
    DocForm,
    Document,
    IndexingStatus,
    IndexVersion,
    IndexVersionStatus,
    MetadataField,
    MetadataType,
    ProcessRule,
    ProcessRules,
    QueryLog,
    RetrievalSource,
    RuleMode,
    Segment,
    SegmentStatus,
    Visibility,
)
from ..parse.docir import ParseReport

__all__ = ["child_out", "dataset_out", "document_out", "query_out", "rule_out", "segment_out"]


#: 存着的解析报告。不校验：早先存的可能是另一些项
type ParseReportOut = Annotated[ParseReport, SkipValidation]
#: 存着的处理规则。不校验：按当时的写法存的
type ProcessRulesOut = Annotated[ProcessRules, SkipValidation]


class DatasetOut(TypedDict):
    id: str
    name: str
    description: str
    icon: str
    set_id: str
    visibility: Visibility
    owner_id: str
    embedding_provider: str | None
    embedding_model: str | None
    retrieval_config: RetrievalSettingsOut
    enhancements: Enhancements
    doc_form: DocForm
    latest_process_rule_id: str | None
    created_by: str
    created_at: str
    updated_at: str
    document_count: int
    word_count: int
    can_admin: NotRequired[bool]
    can_write: NotRequired[bool]
    #: 我对这个库的有效级别（公有的库至少 READ）
    my_level: NotRequired[LevelName]


def dataset_out(
    ds: Dataset,
    index: IndexVersion | None = None,
    *,
    stats: dict[str, int] | None = None,
    level: Level | None = None,
    can_write: bool | None = None,
    can_admin: bool | None = None,
) -> DatasetOut:
    """index：库在用的（active）索引版本，给出向量模型。
    level：当前用户的有效级别（来自用户中心数据权限）。"""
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
        "retrieval_config": cast(RetrievalSettings, ds.retrieval_config),
        "enhancements": normalize_enhancements(ds.enhancements),
        "doc_form": ds.doc_form,
        "latest_process_rule_id": str(ds.latest_process_rule_uuid)
        if ds.latest_process_rule_uuid
        else None,
        "created_by": ds.created_by,
        "created_at": iso(ds.created_at),
        "updated_at": iso(ds.updated_at),
        "document_count": (stats or {}).get("document_count", 0),
        "word_count": (stats or {}).get("word_count", 0),
    }
    if level is not None:
        out["my_level"] = level.code
    if can_write is not None:
        out["can_write"] = can_write
    if can_admin is not None:
        out["can_admin"] = can_admin
    return out


class SourceFile(TypedDict, total=False):
    """上传的原文件。"""

    filename: str
    size: int
    mime: str | None
    extension: str


class DocumentOut(TypedDict):
    id: str
    dataset_id: str
    batch: str
    position: int
    name: str
    #: 眼下只有 upload_file（上传的文件，有原文件可以下载）
    data_source_type: str
    data_source_info: SourceFile
    doc_form: DocForm
    indexing_status: IndexingStatus
    error: str | None
    enabled: bool
    archived: bool
    available: bool
    parse_report: ParseReportOut | None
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
    created_at: str


def document_out(doc: Document, *, segments: tuple[int, int] | None = None) -> DocumentOut:
    total, done = segments or (0, 0)
    return {
        "id": str(doc.uuid),
        "dataset_id": str(doc.dataset_uuid),
        "batch": doc.batch,
        "position": doc.position,
        "name": doc.name,
        "data_source_type": doc.data_source_type,
        # 对象存储里的位置（object_key）不给
        "data_source_info": cast(
            SourceFile,
            {k: v for k, v in doc.data_source_info.items() if k in SourceFile.__annotations__},
        ),
        "doc_form": doc.doc_form,
        "indexing_status": doc.indexing_status,
        "error": doc.error,
        "enabled": doc.enabled,
        "archived": doc.archived,
        "available": doc.available,
        "parse_report": cast(ParseReport, doc.parse_report) if doc.parse_report else None,
        "metadata": doc.doc_metadata or {},
        "version_group": str(doc.version_group) if doc.version_group else None,
        "is_current": doc.is_current,
        "valid_from": iso(doc.valid_from),
        "valid_to": iso(doc.valid_to),
        "word_count": doc.word_count,
        "segment_count": total,
        "completed_segments": done,
        "indexing_latency": doc.indexing_latency,
        "processing_started_at": iso(doc.processing_started_at),
        "parsing_completed_at": iso(doc.parsing_completed_at),
        "splitting_completed_at": iso(doc.splitting_completed_at),
        "completed_at": iso(doc.completed_at),
        "paused_at": iso(doc.paused_at),
        "created_by": doc.created_by,
        "created_at": iso(doc.created_at),
    }


class RuleOut(TypedDict):
    id: str
    mode: RuleMode
    rules: ProcessRulesOut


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
    #: 切出来的，还是人手工加、改过的
    type: ChildSource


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
    status: SegmentStatus
    error: str | None
    created_by: str
    updated_by: str | None
    created_at: str
    updated_at: str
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
        "created_at": iso(seg.created_at),
        "updated_at": iso(seg.updated_at),
    }
    if children is not None:
        out["child_chunks"] = [child_out(c) for c in children]
    return out


class QueryOut(TypedDict):
    id: str
    query: str
    source: RetrievalSource
    source_ref: str | None
    hits: int
    retrieval_id: str | None
    created_by: str
    created_at: str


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
        "created_at": iso(q.created_at),
    }


class IndexProgress(TypedDict, total=False):
    """索引版本建到哪了。"""

    #: 已经写进去的文档数、向量数
    documents: int
    points: int
    #: 建这个版本时还在入库的文档：等它们停下来补完才算建好
    early: list[str]
    #: 收尾时清掉的、文档已经删了的向量数
    orphans_removed: int


class IndexVersionOut(TypedDict):
    id: str
    version: int
    embedding_provider: str
    embedding_model: str
    embedding_dim: int
    status: IndexVersionStatus
    auto_activate: bool
    progress: IndexProgress | None
    error: str | None
    created_by: str
    created_at: str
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
        # 续跑用的位置（cursor）不给
        "progress": cast(
            IndexProgress,
            {k: n for k, n in v.progress.items() if k in IndexProgress.__annotations__},
        )
        if v.progress
        else None,
        "error": v.error,
        "created_by": v.created_by,
        "created_at": iso(v.created_at),
        "activated_at": iso(v.activated_at),
    }


class MetadataFieldOut(TypedDict):
    #: 内置字段没有编号
    id: str | None
    name: str
    type: MetadataType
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
