"""管理接口（c4-model/knowledge/component-api.html · 管理接口）：/v1 下的知识库、文档、分段、共享、
索引版本、元数据和存储用量（路径形状贴近 Dify 知识库 API）。检索相关的在检索接口（api/search.py）。
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Annotated, Any, Literal, NotRequired, TypedDict, cast
from urllib.parse import quote
from uuid import UUID

from atlas_ucclient import GrantInfo, GrantLevel, Level, LevelName
from fastapi import APIRouter, Depends, File, Form, Query, Response
from fastapi import UploadFile as FastUploadFile
from pydantic import BaseModel, Field

from ..access.auth import verified_tenant
from ..access.permission import DatasetAccess
from ..access.perms import Grant
from ..dataset.datasets import DatasetService, SharingPresetName
from ..dataset.fields import BUILTIN_FIELDS
from ..dataset.retrieval_config import DEFAULT_RETRIEVAL_CONFIG, RetrievalSettings
from ..db.models import (
    DocForm,
    Document,
    MetadataType,
    ProcessRules,
    StructureRule,
    Visibility,
)
from ..document.documents import (
    ChunkEstimate,
    DocumentFilter,
    DocumentService,
    DuplicateHint,
    StatusAction,
    UploadFile,
    VersionHint,
)
from ..document.limits import UploadLimits
from ..errors import Invalid, NotFound
from ..index.index_versions import IndexVersions
from ..models.model_platform import ServiceKeys, parse_client
from ..parse import SUPPORTED_EXTENSIONS
from ..parse.docir import ParseReport
from ..retrieval.retention import RETRIEVAL_LOG_DAYS
from ..retrieval.service import KnowledgeRetrieval
from ..runtime import Runtime
from ..segment.index_processor import (
    AUTOMATIC_RULES,
    HIERARCHICAL_DEFAULT_RULES,
    STRUCTURE_TEXT_DEFAULTS,
)
from ..segment.segments import SegmentService
from .deps import PrincipalDep, RuntimeDep, SessionDep
from .serializers import (
    ChildOut,
    DatasetOut,
    DocumentOut,
    FoundDocumentOut,
    IndexVersionOut,
    MetadataFieldOut,
    ParseReportOut,
    RuleOut,
    SegmentOut,
    child_out,
    dataset_out,
    document_out,
    index_version_out,
    metadata_field_out,
    rule_out,
    segment_out,
)

# ★ 先核对租户、进入它（auth.verified_tenant），之后的读写都按它自动过滤
router = APIRouter(prefix="/v1", dependencies=[Depends(verified_tenant)])
logger = logging.getLogger(__name__)

Page = Annotated[int, Query(ge=1)]
Limit = Annotated[int, Query(ge=1, le=100)]


# ───────────────────────────────────────────── 元信息


async def _key_models(keys: ServiceKeys, spec: str | None) -> list[str]:
    """服务级客户端 Key 此刻可用的模型；没配、不可用、平台暂时不可用都给空（只列本地模型）。"""
    client = parse_client(spec)
    if client is None:
        return []
    try:
        found = await asyncio.to_thread(keys.get, client)
    except Exception:
        logger.warning("模型管理平台不可用，建库时只列本地模型", exc_info=True)
        return []
    return list(found.models) if found.usable else []


async def _remote_options(rt: Runtime) -> tuple[list[str], list[str]]:
    """可选的远程嵌入、重排模型：embedding_client / rerank_client 这两把服务级客户端 Key 的
    可用模型。没接模型平台就没有远程模型。"""
    keys = rt.service_keys
    if keys is None:
        return [], []
    return (
        await _key_models(keys, rt.settings.embedding_client),
        await _key_models(keys, rt.settings.rerank_client),
    )


class ModelOption(TypedDict):
    """能选的一个向量模型 / 重排模型。"""

    provider: str
    model: str


class KnowledgeMetaOut(TypedDict):
    supported_extensions: list[str]
    upload_max_bytes: int
    max_segmentation_length: int
    automatic_rules: ProcessRules
    hierarchical_default_rules: ProcessRules
    structure_text_defaults: StructureRule
    default_retrieval_config: RetrievalSettings
    embedding_models: list[ModelOption]
    rerank_models: list[ModelOption]
    operations: list[str]
    trace_url_template: str | None


@router.get("/meta")
async def meta(rt: RuntimeDep, p: PrincipalDep) -> KnowledgeMetaOut:
    embeddings, rerankers = await _remote_options(rt)
    limits = await UploadLimits.load(rt.config)
    # 模型网关的 /v1/rerank 是 Cohere 形状
    rerank_provider = "cohere_compatible"
    return {
        "supported_extensions": sorted(SUPPORTED_EXTENSIONS),
        "upload_max_bytes": limits.upload_max_bytes,
        "max_segmentation_length": limits.max_segment_length,
        "automatic_rules": AUTOMATIC_RULES,
        "hierarchical_default_rules": HIERARCHICAL_DEFAULT_RULES,
        "structure_text_defaults": STRUCTURE_TEXT_DEFAULTS,
        "default_retrieval_config": DEFAULT_RETRIEVAL_CONFIG,
        "embedding_models": [
            {"provider": "fastembed", "model": rt.settings.embedding_model},
            *[ModelOption(provider="openai_compatible", model=m) for m in embeddings],
        ],
        "rerank_models": [
            {"provider": "fastembed", "model": rt.settings.rerank_model},
            *[ModelOption(provider=rerank_provider, model=m) for m in rerankers],
        ],
        "operations": sorted(p.operations & {"kb:create"}),
        "trace_url_template": rt.settings.trace_url_template or None,
    }


# ───────────────────────────────────────────── 知识库


class DatasetBody(BaseModel):
    name: str | None = None
    description: str | None = None
    icon: str | None = None
    #: 所属知识集（新建时必须是它的维护人；改 = 移到别的知识集）
    set_id: UUID | None = None
    visibility: Visibility | None = None
    permission: SharingPresetName | None = None
    members: list[Any] | None = None
    embedding_provider: str | None = None
    embedding_model: str | None = None
    retrieval_config: dict[str, Any] | None = None
    enhancements: dict[str, Any] | None = None
    doc_form: DocForm | None = None


class GrantSubject(BaseModel):
    type: Literal["user", "dept"]
    id: str


class GrantBody(BaseModel):
    """共享（用户中心数据权限）：READ 只读 / WRITE 读写 / OWNER 所有者。"""

    level: GrantLevel
    subjects: list[GrantSubject] = Field(min_length=1)
    include_sub: bool = True


class GrantPatch(BaseModel):
    level: GrantLevel | None = None
    include_sub: bool | None = None


class CapacityOut(TypedDict):
    quota_bytes: int | None
    used_bytes: int
    is_default: bool


@router.get("/capacity")
async def capacity(_p: PrincipalDep, s: SessionDep, rt: RuntimeDep) -> CapacityOut:
    """本租户知识库文件的存储份额和用量（只有数字；租户设置页展示）。quota_bytes null = 不限。"""
    u = await rt.storage_capacity.usage(s)
    return {"quota_bytes": u.quota_bytes, "used_bytes": u.used_bytes, "is_default": u.is_default}


class DatasetPageOut(TypedDict):
    data: list[DatasetOut]
    total: int
    page: int
    limit: int


@router.get("/datasets")
async def list_datasets(
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
    page: Page = 1,
    limit: Limit = 20,
    keyword: str | None = None,
    set_id: UUID | None = None,
) -> DatasetPageOut:
    svc = DatasetService(session, rt)
    rows, total = await svc.list(p, page=page, limit=limit, keyword=keyword, set_uuid=set_id)
    stats = await svc.stats([d.uuid for d in rows])
    actives = await IndexVersions.active_of(session, [d.uuid for d in rows])
    vis = svc.last_visibility
    return {
        "data": [
            dataset_out(
                d,
                actives.get(d.uuid),
                stats=stats.get(d.uuid),
                level=vis.level(d) if vis else None,
            )
            for d in rows
        ],
        "total": total,
        "page": page,
        "limit": limit,
    }


@router.post("/datasets", status_code=201)
async def create_dataset(
    body: DatasetBody, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> DatasetOut:
    svc = DatasetService(session, rt)
    ds = await svc.create(p, body.model_dump(exclude_unset=True))
    active = await IndexVersions.active(session, ds.uuid)
    return dataset_out(ds, active, level=Level.OWNER, can_write=True, can_admin=True)


@router.get("/datasets/{dataset_id}")
async def get_dataset(
    dataset_id: UUID, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> DatasetOut:
    svc = DatasetService(session, rt)
    access = await svc.access(dataset_id, p)
    stats = await svc.stats([dataset_id])
    return dataset_out(
        access.ds,
        await IndexVersions.active(session, dataset_id),
        stats=stats.get(dataset_id),
        level=access.level,
        can_write=access.can_write,
        can_admin=access.is_admin,
    )


@router.patch("/datasets/{dataset_id}")
async def update_dataset(
    dataset_id: UUID, body: DatasetBody, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> DatasetOut:
    svc = DatasetService(session, rt)
    access = await svc.access(dataset_id, p)
    ds = await svc.update(access, body.model_dump(exclude_unset=True))
    await IndexVersions(session, rt).change_model(
        access, provider=body.embedding_provider, model=body.embedding_model
    )
    return dataset_out(
        ds,
        await IndexVersions.active(session, ds.uuid),
        level=access.level,
        can_write=access.can_write,
        can_admin=access.is_admin,
    )


@router.delete("/datasets/{dataset_id}", status_code=204)
async def delete_dataset(
    dataset_id: UUID, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> None:
    svc = DatasetService(session, rt)
    await svc.delete(await svc.access(dataset_id, p))


# ───────────────────────────────────────────── 共享（用户中心数据权限 AtlasKnowledgeBase）


class DatasetGrantsOut(TypedDict):
    data: list[GrantInfo]
    my_level: LevelName
    can_manage: bool


@router.get("/datasets/{dataset_id}/grants")
async def list_grants(
    dataset_id: UUID, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> DatasetGrantsOut:
    """这个库的共享情况。能看到库的人都能看（与用户中心「数据授权」页同样的可见性）。"""
    svc = DatasetService(session, rt)
    access = await svc.access(dataset_id, p)
    return {
        "data": await svc.grants(access),
        "my_level": access.level.code,
        "can_manage": access.is_admin,
    }


@router.post("/datasets/{dataset_id}/grants", status_code=201)
async def add_grants(
    dataset_id: UUID, body: GrantBody, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> dict[str, bool]:
    svc = DatasetService(session, rt)
    access = await svc.access(dataset_id, p)
    await svc.add_grants(
        access,
        [
            Grant(body.level, s.type, s.id, body.include_sub and s.type == "dept")
            for s in body.subjects
        ],
    )
    return {"ok": True}


@router.patch("/datasets/{dataset_id}/grants/{acl_id}")
async def update_grant(
    dataset_id: UUID,
    acl_id: str,
    body: GrantPatch,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
) -> dict[str, bool]:
    svc = DatasetService(session, rt)
    access = await svc.access(dataset_id, p)
    await svc.update_grant(access, acl_id, level=body.level, include_sub=body.include_sub)
    return {"ok": True}


@router.delete("/datasets/{dataset_id}/grants/{acl_id}", status_code=204)
async def revoke_grant(
    dataset_id: UUID, acl_id: str, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> None:
    svc = DatasetService(session, rt)
    await svc.revoke_grant(await svc.access(dataset_id, p), acl_id)


# ───────────────────────────────────────────── 索引版本（换向量模型，§6.2）


class IndexVersionBody(BaseModel):
    embedding_provider: str = "fastembed"
    embedding_model: str
    #: 构建完成后自动切换；否则构建完成（ready）后手动切换（可先用 hit-testing 对比）
    auto_activate: bool = False


class IndexVersionsOut(TypedDict):
    data: list[IndexVersionOut]


@router.get("/datasets/{dataset_id}/index-versions")
async def list_index_versions(
    dataset_id: UUID, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> IndexVersionsOut:
    access = await DatasetService(session, rt).access(dataset_id, p)
    rows = await IndexVersions(session, rt).list(access.ds)
    return {"data": [index_version_out(v) for v in rows]}


@router.post("/datasets/{dataset_id}/index-versions", status_code=202)
async def create_index_version(
    dataset_id: UUID, body: IndexVersionBody, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> IndexVersionOut:
    access = await DatasetService(session, rt).access(dataset_id, p)
    v = await IndexVersions(session, rt).create(
        access,
        provider=body.embedding_provider,
        model=body.embedding_model,
        auto_activate=body.auto_activate,
    )
    return index_version_out(v)


@router.post("/datasets/{dataset_id}/index-versions/{version_id}/activate")
async def activate_index_version(
    dataset_id: UUID, version_id: UUID, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> IndexVersionOut:
    access = await DatasetService(session, rt).access(dataset_id, p)
    svc = IndexVersions(session, rt)
    v = await svc.activate(access, await svc.get(access.ds, version_id))
    return index_version_out(v)


@router.delete("/datasets/{dataset_id}/index-versions/{version_id}", status_code=204)
async def delete_index_version(
    dataset_id: UUID, version_id: UUID, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> None:
    access = await DatasetService(session, rt).access(dataset_id, p)
    svc = IndexVersions(session, rt)
    await svc.delete(access, await svc.get(access.ds, version_id))


# ───────────────────────────────────────────── 元数据字段（§7.2）


class MetadataFieldBody(BaseModel):
    name: str
    type: MetadataType = "string"
    description: str = ""
    options: list[str] | None = None
    multi: bool = False
    llm_extract: bool = False


class MetadataFieldsOut(TypedDict):
    data: list[MetadataFieldOut]


@router.get("/datasets/{dataset_id}/metadata-fields")
async def list_metadata_fields(
    dataset_id: UUID, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> MetadataFieldsOut:
    access = await DatasetService(session, rt).access(dataset_id, p)
    rows = await DatasetService(session, rt).list_fields(access)
    builtin: list[MetadataFieldOut] = [
        {
            "name": f.name,
            "type": f.type,
            "id": None,
            "description": f.description,
            "options": [],
            "multi": False,
            "llm_extract": False,
            "builtin": True,
        }
        for f in BUILTIN_FIELDS.values()
    ]
    return {"data": [*builtin, *(metadata_field_out(r) for r in rows)]}


@router.post("/datasets/{dataset_id}/metadata-fields", status_code=201)
async def create_metadata_field(
    dataset_id: UUID, body: MetadataFieldBody, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> MetadataFieldOut:
    access = await DatasetService(session, rt).access(dataset_id, p)
    row = await DatasetService(session, rt).create_field(access, body.model_dump())
    return metadata_field_out(row)


@router.delete("/datasets/{dataset_id}/metadata-fields/{name}", status_code=204)
async def delete_metadata_field(
    dataset_id: UUID, name: str, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> None:
    access = await DatasetService(session, rt).access(dataset_id, p)
    await DatasetService(session, rt).delete_field(access, name)


# ───────────────────────────────────────────── 文档


def _json_form(raw: str | None, label: str) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise Invalid(f"{label} 不是合法的 JSON") from exc
    if not isinstance(value, dict):
        raise Invalid(f"{label} 必须是对象")
    return value


async def _files(files: list[FastUploadFile]) -> list[UploadFile]:
    out = []
    # 逐个：读已经传上来的文件，不发请求
    for f in files:
        out.append(
            UploadFile(
                filename=f.filename or "unnamed", data=await f.read(), content_type=f.content_type
            )
        )
    return out


@router.post("/datasets/indexing-estimate")
async def indexing_estimate(
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
    file: Annotated[FastUploadFile, File()],
    doc_form: Annotated[DocForm, Form()] = "text_model",
    process_rule: Annotated[str | None, Form()] = None,
) -> ChunkEstimate:
    (f,) = await _files([file])
    return await DocumentService(session, rt).estimate(
        f, doc_form=doc_form, process_rule=_json_form(process_rule, "process_rule")
    )


class DocumentsUploadedOut(TypedDict):
    batch: str
    documents: list[DocumentOut]
    version_hints: list[VersionHint]
    duplicate_hints: list[DuplicateHint]


@router.post("/datasets/{dataset_id}/documents", status_code=201)
async def upload_documents(
    dataset_id: UUID,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
    files: Annotated[list[FastUploadFile], File()],
    process_rule: Annotated[str | None, Form()] = None,
    doc_form: Annotated[DocForm | None, Form()] = None,
    metadata: Annotated[str | None, Form()] = None,
    valid_from: Annotated[str | None, Form()] = None,
    valid_to: Annotated[str | None, Form()] = None,
    supersedes: Annotated[UUID | None, Form()] = None,
) -> DocumentsUploadedOut:
    """可选：metadata（JSON 对象）、生效区间、
    supersedes（作为哪份文档的新版本）。返回里带两种提示：version_hints（像是库里某份的新版本）、
    duplicate_hints（和库里某份内容完全相同）。"""
    access = await DatasetService(session, rt).access(dataset_id, p)
    svc = DocumentService(session, rt)
    batch, docs = await svc.upload(
        access,
        await _files(files),
        process_rule=_json_form(process_rule, "process_rule"),
        doc_form=doc_form,
        attrs={
            "metadata": _json_form(metadata, "metadata"),
            "valid_from": valid_from,
            "valid_to": valid_to,
            "supersedes": supersedes,
        },
    )
    return {
        "batch": batch,
        "documents": [document_out(d) for d in docs],
        # 名字和库里的只差年份、年份更新的：前端问上传的人要不要设为新版本
        "version_hints": await svc.version_hints(access.ds.uuid, docs),
        # 内容和库里已有的完全相同的：前端提示，删不删由上传的人定
        "duplicate_hints": await svc.duplicate_hints(access.ds.uuid, docs),
    }


class DocumentPageOut(TypedDict):
    data: list[DocumentOut]
    total: int
    page: int
    limit: int


@router.get("/datasets/{dataset_id}/documents")
async def list_documents(
    dataset_id: UUID,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
    page: Page = 1,
    limit: Limit = 20,
    keyword: str | None = None,
    status: DocumentFilter | None = None,
) -> DocumentPageOut:
    access = await DatasetService(session, rt).access(dataset_id, p)
    svc = DocumentService(session, rt)
    rows, total = await svc.list(access, page=page, limit=limit, keyword=keyword, status=status)
    counts = await svc.segment_counts([d.uuid for d in rows])
    return {
        "data": [document_out(d, segments=counts.get(d.uuid)) for d in rows],
        "total": total,
        "page": page,
        "limit": limit,
    }


class FoundDocumentPageOut(TypedDict):
    data: list[FoundDocumentOut]
    total: int
    page: int
    limit: int


@router.get("/documents")
async def search_documents(
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
    keyword: Annotated[str, Query(min_length=1, max_length=255)],
    page: Page = 1,
    limit: Limit = 20,
) -> FoundDocumentPageOut:
    """在我能读的全部库里按文件名找文档：知识库首页的「找文档」（产品走查 2026-12-17 #10）。"""
    svc = DocumentService(session, rt)
    rows, total = await svc.search(p, keyword, page=page, limit=limit)
    counts = await svc.segment_counts([d.uuid for d, _ in rows])
    return {
        "data": [
            {**document_out(d, segments=counts.get(d.uuid)), "dataset_name": ds.name}
            for d, ds in rows
        ],
        "total": total,
        "page": page,
        "limit": limit,
    }


class BatchDocumentsOut(TypedDict):
    data: list[DocumentOut]


@router.get("/datasets/{dataset_id}/batches/{batch}/indexing-status")
async def batch_status(
    dataset_id: UUID, batch: str, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> BatchDocumentsOut:
    access = await DatasetService(session, rt).access(dataset_id, p)
    svc = DocumentService(session, rt)
    docs = await svc.batch(access, batch)
    counts = await svc.segment_counts([d.uuid for d in docs])
    return {"data": [document_out(d, segments=counts.get(d.uuid)) for d in docs]}


class DocumentCitations(TypedDict):
    count: int
    days: int | None


class DocumentDetailOut(DocumentOut):
    process_rule: RuleOut | None
    citations: DocumentCitations


@router.get("/datasets/{dataset_id}/documents/{document_id}")
async def get_document(
    dataset_id: UUID, document_id: UUID, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> DocumentDetailOut:
    access = await DatasetService(session, rt).access(dataset_id, p)
    svc = DocumentService(session, rt)
    doc = await svc.get(access, document_id)
    counts = await svc.segment_counts([doc.uuid])
    # 被引用次数只在详情里算（要展开检索记录），列表不带
    days = await rt.config.get(RETRIEVAL_LOG_DAYS)
    return {
        **document_out(doc, segments=counts.get(doc.uuid)),
        "process_rule": rule_out(await svc.process_rule(doc.process_rule_uuid)),
        "citations": {
            "count": await KnowledgeRetrieval(session, rt).citations(doc, days=days),
            "days": days if days > 0 else None,
        },
    }


@router.get("/datasets/{dataset_id}/documents/{document_id}/file", response_class=Response)
async def download_document_file(
    dataset_id: UUID, document_id: UUID, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> Response:
    """上传的原文件（能读这个库就能下）：文档详情里「下载原文件」（产品走查 2026-12-17 #11）。"""
    access = await DatasetService(session, rt).access(dataset_id, p)
    doc = await DocumentService(session, rt).get(access, document_id)
    key = (doc.data_source_info or {}).get("object_key")
    if doc.data_source_type != "upload_file" or not key:
        raise NotFound("这份文档没有原文件")
    try:
        data = await asyncio.to_thread(rt.storage.get, key)
    except Exception as exc:
        raise NotFound("原文件不在了") from exc
    filename = str(doc.data_source_info.get("filename") or doc.name)
    return Response(
        content=data,
        media_type=str(doc.data_source_info.get("mime") or "application/octet-stream"),
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


_ASSET_NAME = re.compile(r"^img\d+\.(png|jpg|gif|webp)$")
_ASSET_MIME = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}


class DocumentDocirOut(TypedDict):
    report: ParseReportOut
    docir: dict[str, Any]


@router.get("/datasets/{dataset_id}/documents/{document_id}/docir")
async def get_document_docir(
    dataset_id: UUID, document_id: UUID, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> DocumentDocirOut:
    """解析预览（doc/knowledge-enterprise-design.html §4.7）：DocIR 的块序列与解析质量报告。"""
    access = await DatasetService(session, rt).access(dataset_id, p)
    doc = await DocumentService(session, rt).get(access, document_id)
    if not doc.docir_key:
        raise NotFound("这份文档还没有解析结果（早于 DocIR 入库，或尚未解析完成）")
    raw = await asyncio.to_thread(rt.storage.get, doc.docir_key)
    return {"report": cast(ParseReport, doc.parse_report or {}), "docir": json.loads(raw)}


@router.get("/datasets/{dataset_id}/documents/{document_id}/assets/{name}", response_class=Response)
async def get_document_asset(
    dataset_id: UUID,
    document_id: UUID,
    name: str,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
) -> Response:
    """文档里抽出的图片（分段正文里的 kb-asset:… 引用指向它）。"""
    access = await DatasetService(session, rt).access(dataset_id, p)
    doc = await DocumentService(session, rt).get(access, document_id)
    m = _ASSET_NAME.match(name)
    if m is None:
        raise NotFound("图片不存在")
    key = f"{access.ds.storage_prefix}/{doc.uuid}/assets/{name}"
    try:
        data = await asyncio.to_thread(rt.storage.get, key)
    except Exception as exc:
        raise NotFound("图片不存在") from exc
    return Response(
        content=data,
        media_type=_ASSET_MIME[m.group(1)],
        headers={"Cache-Control": "private, max-age=3600"},
    )


class RenameBody(BaseModel):
    """文档属性修改：名称、元数据、生效区间、是否当前版本（改完只更新 payload）。"""

    name: str | None = None
    metadata: dict[str, Any] | None = None
    valid_from: str | None = None
    valid_to: str | None = None
    is_current: bool | None = None


@router.patch("/datasets/{dataset_id}/documents/{document_id}")
async def rename_document(
    dataset_id: UUID,
    document_id: UUID,
    body: RenameBody,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
) -> DocumentOut:
    access = await DatasetService(session, rt).access(dataset_id, p)
    svc = DocumentService(session, rt)
    doc = await svc.get(access, document_id)
    if body.name is not None:
        doc = await svc.rename(access, doc, body.name)
    attrs = body.model_dump(exclude_unset=True, exclude={"name"})
    if attrs:
        doc = await svc.set_attributes(access, doc, attrs)
    return document_out(doc)


@router.delete("/datasets/{dataset_id}/documents/{document_id}", status_code=204)
async def delete_document(
    dataset_id: UUID, document_id: UUID, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> None:
    access = await DatasetService(session, rt).access(dataset_id, p)
    svc = DocumentService(session, rt)
    await svc.delete(access, [await svc.get(access, document_id)])


class ResegmentBody(BaseModel):
    #: {mode, rules}，同上传；不给 = 自动
    process_rule: dict[str, Any] | None = None


class ResegmentedOut(TypedDict):
    batch: str
    documents: list[DocumentOut]


@router.post("/datasets/{dataset_id}/documents/{document_id}/resegment", status_code=201)
async def resegment_document(
    dataset_id: UUID,
    document_id: UUID,
    body: ResegmentBody,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
) -> ResegmentedOut:
    """用新的分段规则重新处理：入库一个新版本，完成后取代旧的（期间旧分段照常能查）。"""
    access = await DatasetService(session, rt).access(dataset_id, p)
    svc = DocumentService(session, rt)
    batch, docs = await svc.resegment(access, await svc.get(access, document_id), body.process_rule)
    return {"batch": batch, "documents": [document_out(d) for d in docs]}


class SupersedePair(BaseModel):
    document_id: UUID
    #: 被它取代的旧版本（同一个库里的文档）
    older: list[UUID] = Field(min_length=1, max_length=20)


class SupersedeBody(BaseModel):
    items: list[SupersedePair] = Field(min_length=1, max_length=100)


class SupersededRow(TypedDict):
    document_id: str
    superseded: list[str]


class SupersededOut(TypedDict):
    items: list[SupersededRow]


@router.post("/datasets/{dataset_id}/documents-supersede")
async def supersede_documents(
    dataset_id: UUID,
    body: SupersedeBody,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
) -> SupersededOut:
    """事后把几份文档设为旧文档的新版本（上传时没指定 supersedes 的）：旧版本不再是当前版本，
    默认不参与检索；按时间点检索还能查到。"""
    access = await DatasetService(session, rt).access(dataset_id, p)
    pairs = {i.document_id: i.older for i in body.items}
    if len(pairs) != len(body.items):
        raise Invalid("同一份新文档只写一次，它取代的旧版本放在一起")
    retired = await DocumentService(session, rt).supersede(access, pairs)
    return {
        "items": [
            {"document_id": str(new), "superseded": [str(d.uuid) for d in olds]}
            for new, olds in retired.items()
        ]
    }


async def _document_action(
    action: Literal["pause", "resume", "retry"],
    dataset_id: UUID,
    document_id: UUID,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
) -> DocumentOut:
    access = await DatasetService(session, rt).access(dataset_id, p)
    svc = DocumentService(session, rt)
    doc = await svc.get(access, document_id)
    if action == "pause":
        doc = await svc.pause(access, doc)
    elif action == "resume":
        doc = await svc.resume(access, doc)
    else:
        (doc,) = await svc.retry(access, [doc])
    return document_out(doc)


@router.post("/datasets/{dataset_id}/documents/{document_id}/pause")
async def pause_document(
    dataset_id: UUID, document_id: UUID, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> DocumentOut:
    return await _document_action("pause", dataset_id, document_id, session, rt, p)


@router.post("/datasets/{dataset_id}/documents/{document_id}/resume")
async def resume_document(
    dataset_id: UUID, document_id: UUID, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> DocumentOut:
    return await _document_action("resume", dataset_id, document_id, session, rt, p)


@router.post("/datasets/{dataset_id}/documents/{document_id}/retry")
async def retry_document(
    dataset_id: UUID, document_id: UUID, session: SessionDep, rt: RuntimeDep, p: PrincipalDep
) -> DocumentOut:
    return await _document_action("retry", dataset_id, document_id, session, rt, p)


class DocumentsBody(BaseModel):
    document_ids: list[UUID] = Field(min_length=1, max_length=500)


class DocumentsUpdatedOut(TypedDict):
    result: Literal["success"]
    documents: NotRequired[list[DocumentOut]]


@router.post("/datasets/{dataset_id}/documents-status/{action}")
async def documents_status(
    dataset_id: UUID,
    action: StatusAction | Literal["retry", "delete"],
    body: DocumentsBody,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
) -> DocumentsUpdatedOut:
    """批量 enable | disable | archive | un_archive | retry | delete。"""
    access = await DatasetService(session, rt).access(dataset_id, p)
    svc = DocumentService(session, rt)
    docs = await svc.many(access, body.document_ids)
    if action == "retry":
        await svc.retry(access, docs)
    elif action == "delete":
        await svc.delete(access, docs)
        return {"result": "success"}
    else:
        await svc.set_status(access, docs, action)
    return {"result": "success", "documents": [document_out(d) for d in docs]}


# ───────────────────────────────────────────── 分段


async def _doc(
    session: SessionDep, rt: RuntimeDep, p: PrincipalDep, dataset_id: UUID, document_id: UUID
) -> tuple[DatasetAccess, Document]:
    access = await DatasetService(session, rt).access(dataset_id, p)
    doc = await DocumentService(session, rt).get(access, document_id)
    return access, doc


class SegmentPageOut(TypedDict):
    data: list[SegmentOut]
    total: int
    page: int
    limit: int
    doc_form: DocForm


@router.get("/datasets/{dataset_id}/documents/{document_id}/segments")
async def list_segments(
    dataset_id: UUID,
    document_id: UUID,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
    page: Page = 1,
    limit: Limit = 20,
    keyword: str | None = None,
    enabled: bool | None = None,
) -> SegmentPageOut:
    _, doc = await _doc(session, rt, p, dataset_id, document_id)
    segs, total, children = await SegmentService(session, rt).list(
        doc, page=page, limit=limit, keyword=keyword, enabled=enabled
    )
    hits = await KnowledgeRetrieval(session, rt).hit_counts(
        doc.dataset_uuid, [s.uuid for s in segs]
    )
    hierarchical = doc.doc_form == "hierarchical_model"
    return {
        "data": [
            segment_out(
                s,
                children.get(str(s.uuid), []) if hierarchical else None,
                hit_count=hits.get(str(s.uuid), 0),
            )
            for s in segs
        ],
        "total": total,
        "page": page,
        "limit": limit,
        "doc_form": doc.doc_form,
    }


class SegmentBody(BaseModel):
    content: str | None = None
    enabled: bool | None = None
    #: 分段级元数据覆盖（§7.2）；null = 去掉覆盖
    metadata: dict[str, Any] | None = None


@router.post("/datasets/{dataset_id}/documents/{document_id}/segments", status_code=201)
async def create_segment(
    dataset_id: UUID,
    document_id: UUID,
    body: SegmentBody,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
) -> SegmentOut:
    access, doc = await _doc(session, rt, p, dataset_id, document_id)
    svc = SegmentService(session, rt)
    seg = await svc.create(access, doc, body.content or "")
    return segment_out(
        seg, await svc.children(seg) if doc.doc_form == "hierarchical_model" else None
    )


@router.patch("/datasets/{dataset_id}/documents/{document_id}/segments/{segment_id}")
async def update_segment(
    dataset_id: UUID,
    document_id: UUID,
    segment_id: UUID,
    body: SegmentBody,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
) -> SegmentOut:
    access, doc = await _doc(session, rt, p, dataset_id, document_id)
    svc = SegmentService(session, rt)
    extra: dict[str, Any] = {}
    if "metadata" in body.model_fields_set:
        extra["metadata"] = body.metadata
    seg = await svc.update(
        access,
        doc,
        await svc.get(doc, segment_id),
        content=body.content,
        enabled=body.enabled,
        **extra,
    )
    hits = await KnowledgeRetrieval(session, rt).hit_counts(doc.dataset_uuid, [seg.uuid])
    return segment_out(
        seg,
        await svc.children(seg) if doc.doc_form == "hierarchical_model" else None,
        hit_count=hits.get(str(seg.uuid), 0),
    )


@router.delete(
    "/datasets/{dataset_id}/documents/{document_id}/segments/{segment_id}", status_code=204
)
async def delete_segment(
    dataset_id: UUID,
    document_id: UUID,
    segment_id: UUID,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
) -> None:
    access, doc = await _doc(session, rt, p, dataset_id, document_id)
    svc = SegmentService(session, rt)
    await svc.delete(access, doc, await svc.get(doc, segment_id))


class ChildBody(BaseModel):
    content: str


@router.post(
    "/datasets/{dataset_id}/documents/{document_id}/segments/{segment_id}/child_chunks",
    status_code=201,
)
async def add_child(
    dataset_id: UUID,
    document_id: UUID,
    segment_id: UUID,
    body: ChildBody,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
) -> ChildOut:
    access, doc = await _doc(session, rt, p, dataset_id, document_id)
    svc = SegmentService(session, rt)
    return child_out(await svc.add_child(access, doc, await svc.get(doc, segment_id), body.content))


@router.patch(
    "/datasets/{dataset_id}/documents/{document_id}/segments/{segment_id}/child_chunks/{child_id}"
)
async def update_child(
    dataset_id: UUID,
    document_id: UUID,
    segment_id: UUID,
    child_id: UUID,
    body: ChildBody,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
) -> ChildOut:
    access, doc = await _doc(session, rt, p, dataset_id, document_id)
    svc = SegmentService(session, rt)
    child = await svc.update_child(
        access, doc, await svc.get(doc, segment_id), child_id, body.content
    )
    return child_out(child)


@router.delete(
    "/datasets/{dataset_id}/documents/{document_id}/segments/{segment_id}/child_chunks/{child_id}",
    status_code=204,
)
async def delete_child(
    dataset_id: UUID,
    document_id: UUID,
    segment_id: UUID,
    child_id: UUID,
    session: SessionDep,
    rt: RuntimeDep,
    p: PrincipalDep,
) -> None:
    access, doc = await _doc(session, rt, p, dataset_id, document_id)
    svc = SegmentService(session, rt)
    await svc.delete_child(access, doc, await svc.get(doc, segment_id), child_id)


# 召回测试、检索、检索记录与漏斗在检索接口（api/search.py）
