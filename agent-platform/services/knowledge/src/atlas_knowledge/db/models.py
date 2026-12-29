from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal, NotRequired, TypedDict
from uuid import UUID, uuid4

from atlas_base import utcnow
from atlas_servicekit import (
    JSONType,
    JSONTypeNullable,
    SpokenJSON,
    SpokenText,
    UTCDateTime,
    UUIDType,
)
from atlas_tenancy import TenantOwned
from sqlalchemy import (
    BigInteger,
    Boolean,
    Float,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "pk": "pk_%(table_name)s",
}


class IndexingStatus(StrEnum):
    """文档入库状态（同 Dify documents.indexing_status）。只在这里定义一次（Demo 式代码排查 #8）：
    排队 → 解析 → 分段 → 写索引 → 完成；进行中的能暂停，出错的能重试，暂停的能继续（回到排队）。"""

    WAITING = "waiting"
    PARSING = "parsing"
    SPLITTING = "splitting"
    INDEXING = "indexing"
    COMPLETED = "completed"
    ERROR = "error"
    PAUSED = "paused"


INDEXING_STATUSES = tuple(IndexingStatus)
IN_PROGRESS = (IndexingStatus.PARSING, IndexingStatus.SPLITTING, IndexingStatus.INDEXING)
UNFINISHED = (IndexingStatus.WAITING, *IN_PROGRESS)
type DocForm = Literal["text_model", "hierarchical_model"]
type Visibility = Literal["public", "private"]
type RuleMode = Literal["automatic", "custom", "structure", "hierarchical"]
type ParentMode = Literal["structure", "paragraph", "full_doc"]
type SegmentStatus = Literal["waiting", "indexing", "completed", "error"]
type ChildSource = Literal["automatic", "customized"]
type RetrievalSource = Literal["hit_testing", "agent", "api", "mcp"]
type IndexVersionStatus = Literal["building", "ready", "active", "retired", "deleted", "failed"]
type MetadataType = Literal["string", "number", "date", "enum"]


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class _Row:
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class KnowledgeSet(TenantOwned, _Row, Base):
    __tablename__ = "kb_knowledge_set"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    icon: Mapped[str] = mapped_column(String(64), default="📁", nullable=False)
    maintainers: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
    top_k: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)


class Dataset(TenantOwned, _Row, Base):
    __tablename__ = "kb_dataset"

    set_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    visibility: Mapped[Visibility] = mapped_column(String(16), default="private", nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    icon: Mapped[str] = mapped_column(String(64), default="📚", nullable=False)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    retrieval_config: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    doc_form: Mapped[DocForm] = mapped_column(String(32), default="text_model", nullable=False)
    enhancements: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    storage_prefix: Mapped[str] = mapped_column(String(255), nullable=False)
    latest_process_rule_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)


class PreProcessingRule(TypedDict):
    id: str
    enabled: bool


class SegmentationRule(TypedDict):
    separator: str
    max_tokens: int
    chunk_overlap: int


class StructureRule(TypedDict):
    max_heading_level: int
    max_length: int
    min_length: int
    semantic_split: NotRequired[bool]


class ProcessRules(TypedDict):
    """一份处理规则。有哪几项看分段结构和 mode（segment/index_processor.py）。"""

    pre_processing_rules: list[PreProcessingRule]
    segmentation: NotRequired[SegmentationRule]
    structure: NotRequired[StructureRule]
    parent_mode: NotRequired[ParentMode]
    subchunk_segmentation: NotRequired[SegmentationRule]
    parser: NotRequired[str]


class ProcessRule(TenantOwned, _Row, Base):
    __tablename__ = "kb_process_rule"

    dataset_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    mode: Mapped[RuleMode] = mapped_column(String(32), nullable=False)
    rules: Mapped[ProcessRules] = mapped_column(JSONType, nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)


class Document(TenantOwned, _Row, Base):
    __tablename__ = "kb_document"

    dataset_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    process_rule_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    batch: Mapped[str] = mapped_column(String(64), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    data_source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    data_source_info: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    doc_form: Mapped[DocForm] = mapped_column(String(32), nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    parse_report: Mapped[dict[str, Any] | None] = mapped_column(SpokenJSON, nullable=True)
    docir_key: Mapped[str | None] = mapped_column(String(512), nullable=True)

    indexing_status: Mapped[IndexingStatus] = mapped_column(
        String(16), default=IndexingStatus.WAITING, nullable=False
    )
    processing_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    parsing_completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    splitting_completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    paused_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable, nullable=True)
    problem = SpokenText("error", "error_text")
    word_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    indexing_latency: Mapped[float | None] = mapped_column(Float, nullable=True)

    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    doc_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    version_group: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True, index=True)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    valid_from: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    valid_to: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)

    def pause(self, by: str) -> None:
        self.paused_by, self.paused_at = by, utcnow()
        if self.indexing_status == IndexingStatus.WAITING:
            self.indexing_status = IndexingStatus.PAUSED

    def requeue(self) -> None:
        self.indexing_status = IndexingStatus.WAITING
        self.paused_at = self.paused_by = self.problem = None

    __table_args__ = (Index(None, "dataset_uuid", "position"), Index(None, "indexing_status"))

    @property
    def available(self) -> bool:
        return self.enabled and not self.archived

    def join_version(self, old: Document) -> None:
        if old.version_group is None:
            old.version_group = old.uuid
        self.version_group = old.version_group
        if self.doc_metadata is None:
            self.doc_metadata = old.doc_metadata


class Segment(TenantOwned, _Row, Base):
    __tablename__ = "kb_segment"

    dataset_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    document_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    title_path: Mapped[list[str] | None] = mapped_column(JSONType, nullable=True)
    source_locator: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    context: Mapped[str | None] = mapped_column(Text, nullable=True)
    meta: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    word_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    index_node_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    index_node_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[SegmentStatus] = mapped_column(String(16), default="waiting", nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (Index(None, "document_uuid", "position"),)


class ChildChunk(TenantOwned, _Row, Base):
    __tablename__ = "kb_child_chunk"

    dataset_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    document_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    segment_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[str | None] = mapped_column(Text, nullable=True)
    word_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    index_node_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    index_node_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    type: Mapped[ChildSource] = mapped_column(String(16), default="automatic", nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)

    __table_args__ = (Index(None, "segment_uuid", "position"),)


class EmbeddingCache(_Row, Base):
    __tablename__ = "kb_embedding_cache"

    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(255), nullable=False)
    text_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)

    __table_args__ = (UniqueConstraint("provider", "model", "text_hash"),)


class QueryLog(TenantOwned, _Row, Base):
    __tablename__ = "kb_query_log"

    dataset_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[RetrievalSource] = mapped_column(String(32), nullable=False)
    source_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    hits: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    retrieval_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)


class Retrieval(TenantOwned, _Row, Base):
    __tablename__ = "kb_retrieval"

    dataset_uuids: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[RetrievalSource] = mapped_column(String(32), nullable=False)
    source_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    stages: Mapped[list[dict[str, Any]]] = mapped_column(SpokenJSON, nullable=False)
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, nullable=False)
    trace_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


LIVE_INDEX_STATUSES: tuple[IndexVersionStatus, ...] = ("building", "ready", "active", "retired")


class IndexVersion(TenantOwned, _Row, Base):
    __tablename__ = "kb_index_version"

    dataset_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(255), nullable=False)
    embedding_dim: Mapped[int] = mapped_column(Integer, nullable=False)
    collection_name: Mapped[str] = mapped_column(String(128), nullable=False)
    shared_collection: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[IndexVersionStatus] = mapped_column(String(16), nullable=False)
    auto_activate: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    progress: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable, nullable=True)
    problem = SpokenText("error", "error_text")
    activated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)

    def note(self, **data: Any) -> None:
        self.progress = {**(self.progress or {}), **data}

    def ready(self) -> None:
        self.status = "ready"

    def fail(self, error: str) -> None:
        self.status, self.problem = "failed", error

    def activate(self) -> None:
        self.status, self.activated_at = "active", utcnow()

    def retire(self) -> None:
        self.status = "retired"

    def delete(self) -> None:
        self.status = "deleted"

    __table_args__ = (
        UniqueConstraint("dataset_uuid", "version"),
        Index(
            "ux_kb_index_version_active",
            "dataset_uuid",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )


class MetadataField(TenantOwned, _Row, Base):
    __tablename__ = "kb_metadata_field"

    dataset_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    type: Mapped[MetadataType] = mapped_column(String(16), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    options: Mapped[list[str] | None] = mapped_column(JSONType, nullable=True)
    multi: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    llm_extract: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    __table_args__ = (UniqueConstraint("dataset_uuid", "name"),)


class EnhanceCacheEntry(TenantOwned, _Row, Base):
    __tablename__ = "kb_enhance_cache"

    cache_key: Mapped[str] = mapped_column(String(512), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (UniqueConstraint("tenant_uuid", "cache_key"), Index(None, "created_at"))


class TenantCapacity(TenantOwned, _Row, Base):
    __tablename__ = "kb_tenant_capacity"

    storage_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_by: Mapped[str] = mapped_column(String(64), nullable=False)

    __table_args__ = (UniqueConstraint("tenant_uuid"),)
