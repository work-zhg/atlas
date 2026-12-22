"""文档（同 Dify DocumentService）：上传、分段预览、状态操作、删除。

★ 入库任务在**事务提交之后**才投递：否则 worker 可能比提交更早读库，读不到文档。
★ 一个文档一个任务（runtime.Dispatcher）。
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import mimetypes
import re
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..access.auth import Principal
from ..access.permission import DatasetAccess, visibility
from ..dataset.events import DatasetDeleted
from ..db.models import (
    UNFINISHED,
    ChildChunk,
    Dataset,
    Document,
    IndexingStatus,
    ProcessRule,
    Segment,
)
from ..db.types import utcnow
from ..errors import Conflict, Invalid, NotFound
from ..index.loader import sync_doc_payloads
from ..index.versions import stores
from ..parse import SUPPORTED_EXTENSIONS, parse
from ..parse.extractor import extension_of
from ..runtime import Runtime
from ..segment import index_processor
from .limits import MB, UploadLimits
from .runner import pause_documents, pause_key, supersede

__all__ = ["DocumentService", "UploadFile", "on_dataset_deleted", "version_key"]

logger = logging.getLogger(__name__)

#: 删文档时的暂停标记留多久：够正在跑的那一批走到下一个检查点
_DELETED_PAUSE_S = 3600


async def on_dataset_deleted(session: AsyncSession, rt: Runtime, ev: DatasetDeleted) -> None:
    """删库：删这个库的文档行，再删它的文件目录（原文件、DocIR、图片）。

    ★ 文件放在最后：前面哪一步失败整个事务回滚时文件还在。删文件失败只记日志，残留不影响结果。
    """
    ds = ev.dataset
    docs = (
        await session.scalars(select(Document.uuid).where(Document.dataset_uuid == ds.uuid))
    ).all()
    await pause_documents(rt.redis, docs, ttl_s=_DELETED_PAUSE_S)
    await session.execute(delete(Document).where(Document.dataset_uuid == ds.uuid))
    prefix = f"{ds.storage_prefix}/"
    try:
        await asyncio.to_thread(rt.storage.delete_prefixes, [prefix])
    except Exception:
        logger.warning("删除知识库原文件失败：%s", prefix, exc_info=True)


#: 名字里的年份（2025、2026 年版……）
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
_YEAR_WORD = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)\s*(?:年度版|年版|年度|年|版)?")
_NAME_NOISE = re.compile(r"[\s_\-·.()（）\[\]【】]+")


def version_key(name: str) -> tuple[str, int] | None:
    """「差旅制度2025版.docx」→（"差旅制度", 2025）：去掉扩展名和年份后的名字，和年份。

    名字里正好有一个年份才算（没有、或有好几个的分不清哪个是版本）。
    """
    stem = name.rsplit(".", 1)[0] if "." in name else name
    years = _YEAR.findall(stem)
    if len(years) != 1:
        return None
    base = _NAME_NOISE.sub("", _YEAR_WORD.sub("", stem)).lower()
    return (base, int(years[0])) if base else None


@dataclass
class UploadFile:
    filename: str
    data: bytes
    content_type: str | None = None


class DocumentService:
    def __init__(self, session: AsyncSession, rt: Runtime) -> None:
        self._s = session
        self._rt = rt

    # ------------------------------------------------------------------ 查询

    async def get(self, access: DatasetAccess, document_uuid: UUID) -> Document:
        doc = await self._s.scalar(
            select(Document).where(
                Document.uuid == document_uuid, Document.dataset_uuid == access.ds.uuid
            )
        )
        if doc is None:
            raise NotFound("文档不存在")
        return doc

    async def list(
        self,
        access: DatasetAccess,
        *,
        page: int = 1,
        limit: int = 20,
        keyword: str | None = None,
        status: str | None = None,
    ) -> tuple[list[Document], int]:
        conds: list[Any] = [Document.dataset_uuid == access.ds.uuid]
        if keyword:
            conds.append(Document.name.ilike(f"%{keyword.strip()}%"))
        if status == "available":
            conds += [Document.enabled.is_(True), Document.archived.is_(False)]
        elif status == "disabled":
            conds.append(Document.enabled.is_(False))
        elif status == "archived":
            conds.append(Document.archived.is_(True))
        elif status:
            conds.append(Document.indexing_status == status)
        total = int(
            await self._s.scalar(select(func.count()).select_from(Document).where(*conds)) or 0
        )
        rows = await self._s.scalars(
            select(Document)
            .where(*conds)
            .order_by(Document.position.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        return list(rows.all()), total

    async def search(
        self, p: Principal, keyword: str, *, page: int = 1, limit: int = 20
    ) -> tuple[list[tuple[Document, Dataset]], int]:
        """在我能读的全部库里按文件名找文档（产品走查 2026-12-17 #10）：最新上传的在前。

        ★ 只找现行版本：被新版本取代的旧文档不列（要找旧版本进那份文档看）。
        """
        kw = keyword.strip()
        if not kw:
            return [], 0
        like = "%" + re.sub(r"([\\%_])", r"\\\1", kw) + "%"
        conds = [
            (await visibility(self._rt.perms, p)).clause,
            Document.is_current.is_(True),
            Document.name.ilike(like, escape="\\"),
        ]
        base = select(Document, Dataset).join(Dataset, Dataset.uuid == Document.dataset_uuid)
        total = int(
            await self._s.scalar(
                select(func.count())
                .select_from(Document)
                .join(Dataset, Dataset.uuid == Document.dataset_uuid)
                .where(*conds)
            )
            or 0
        )
        rows = await self._s.execute(
            base.where(*conds)
            .order_by(Document.created_at.desc(), Document.id.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        return [(d, ds) for d, ds in rows.all()], total

    async def segment_counts(self, document_uuids: list[UUID]) -> dict[UUID, tuple[int, int]]:
        """文档 → (分段总数, 已完成数)。"""
        if not document_uuids:
            return {}
        rows = await self._s.execute(
            select(
                Segment.document_uuid,
                func.count(Segment.id),
                func.count(Segment.id).filter(Segment.status == "completed"),
            )
            .where(Segment.document_uuid.in_(document_uuids))
            .group_by(Segment.document_uuid)
        )
        return {u: (int(t), int(c)) for u, t, c in rows.all()}

    async def batch(self, access: DatasetAccess, batch: str) -> list[Document]:
        rows = await self._s.scalars(
            select(Document)
            .where(Document.dataset_uuid == access.ds.uuid, Document.batch == batch)
            .order_by(Document.position)
        )
        return list(rows.all())

    async def process_rule(self, rule_uuid: UUID) -> ProcessRule | None:
        return await self._s.scalar(select(ProcessRule).where(ProcessRule.uuid == rule_uuid))

    # ------------------------------------------------------------------ 预览

    @staticmethod
    def _check_file(f: UploadFile, limits: UploadLimits) -> str:
        ext = extension_of(f.filename)
        if ext not in SUPPORTED_EXTENSIONS:
            raise Invalid(f"不支持的文件类型：.{ext}", supported=sorted(SUPPORTED_EXTENSIONS))
        if len(f.data) > limits.upload_max_bytes:
            raise Invalid(f"文件「{f.filename}」超过 {limits.upload_max_bytes // MB}MB")
        if not f.data:
            raise Invalid(f"文件「{f.filename}」是空的")
        return ext

    @staticmethod
    def _rule(
        doc_form: str, process_rule: dict[str, Any] | None, limits: UploadLimits
    ) -> tuple[str, dict[str, Any]]:
        process_rule = process_rule or {}
        default_mode = "hierarchical" if doc_form == "hierarchical_model" else "automatic"
        return index_processor.normalize_process_rule(
            str(process_rule.get("mode") or default_mode),
            process_rule.get("rules"),
            doc_form=doc_form,
            max_length=limits.max_segment_length,
        )

    async def estimate(
        self, f: UploadFile, *, doc_form: str, process_rule: dict[str, Any] | None
    ) -> dict[str, Any]:
        """分段预览（同 Dify indexing-estimate）：返回前 10 段与总数。"""
        limits = await UploadLimits.load(self._rt.config)
        self._check_file(f, limits)
        _, rules = self._rule(doc_form, process_rule, limits)
        ir = await asyncio.to_thread(parse, f.filename, f.data, rules.get("parser") or "auto")
        embed = None
        if (rules.get("structure") or {}).get("semantic_split"):
            # 预览不属于某个知识库：语义分段用默认向量模型（与入库时可能略有差异）
            model = await asyncio.to_thread(
                self._rt.registry.embedding, "fastembed", self._rt.settings.embedding_model
            )
            embed = model.embed_documents
        nodes = await asyncio.to_thread(
            index_processor.transform_ir,
            ir,
            doc_form=doc_form,
            rules=rules,
            embed=embed,
            doc_title=index_processor.doc_title_of(ir, f.filename),
        )
        preview = []
        for n in nodes[:10]:
            item: dict[str, Any] = {
                "content": n.page_content,
                "word_count": len(n.page_content),
                "title_path": n.metadata.get("title_path") or [],
            }
            if n.children is not None:
                item["child_chunks"] = [c.page_content for c in n.children[:20]]
                item["child_count"] = len(n.children)
            preview.append(item)
        return {
            "total_segments": len(nodes),
            "total_words": sum(len(n.page_content) for n in nodes),
            "preview": preview,
            "rules": rules,
        }

    # ------------------------------------------------------------------ 上传

    async def upload(
        self,
        access: DatasetAccess,
        files: list[UploadFile],
        *,
        process_rule: dict[str, Any] | None,
        doc_form: str | None = None,
        attrs: dict[str, Any] | None = None,
    ) -> tuple[str, list[Document]]:
        """attrs：文档属性（metadata / valid_from / valid_to / supersedes），
        批内各文档相同。"""
        from ..dataset.metadata import MetadataService, _when

        access.require_write()
        ds = access.ds
        if not files:
            raise Invalid("请选择要上传的文件")
        attrs = attrs or {}
        meta_svc = MetadataService(self._s, self._rt)
        doc_metadata = await meta_svc.normalize_metadata(access, attrs.get("metadata"))
        valid_from = _when(attrs.get("valid_from"), "valid_from")
        valid_to = _when(attrs.get("valid_to"), "valid_to")
        old: Document | None = None
        if attrs.get("supersedes"):
            if len(files) != 1:
                raise Invalid("上传新版本时一次只能传一个文件")
            old = await self._s.scalar(
                select(Document).where(
                    Document.uuid == UUID(str(attrs["supersedes"])),
                    Document.dataset_uuid == ds.uuid,
                )
            )
            if old is None:
                raise NotFound("要替换的旧版本文档不存在")
        doc_form = doc_form or ds.doc_form
        count = int(
            await self._s.scalar(
                select(func.count()).select_from(Document).where(Document.dataset_uuid == ds.uuid)
            )
            or 0
        )
        if doc_form != ds.doc_form and count:
            raise Invalid("同一知识库内的文档须使用相同的分段结构")
        limits = await UploadLimits.load(self._rt.config)
        if count + len(files) > limits.max_documents:
            raise Invalid(f"单个知识库最多 {limits.max_documents} 份文档")
        exts = [self._check_file(f, limits) for f in files]
        # 租户的知识库存储份额（运营中心定）：放不下就整批拒绝，什么都不存
        await self._rt.storage_capacity.check(self._s, sum(len(f.data) for f in files))
        mode, rules = self._rule(doc_form, process_rule, limits)

        # ★ 先把文件放进对象存储、再开短事务落库：原先在事务里逐个写文件，一直占着数据库连接，
        #   多人同时上传时连接池被占满，连只在浏览的人也 500（多人验证 2026-12-14 #3）。
        #   到这里只读过库：提交一下，把连接交还连接池
        await self._s.commit()
        staged: list[tuple[UUID, UploadFile, str, str, str | None]] = []
        for f, ext in zip(files, exts, strict=True):
            doc_uuid = uuid4()
            key = f"{ds.storage_prefix}/{doc_uuid}/{f.filename.rsplit('/', 1)[-1]}"
            mime = f.content_type or mimetypes.guess_type(f.filename)[0]
            await asyncio.to_thread(self._rt.storage.put, key, f.data, mime)
            staged.append((doc_uuid, f, ext, key, mime))

        if doc_form != ds.doc_form:  # 空库第一次上传，定下分段结构
            ds.doc_form = doc_form
        rule = ProcessRule(dataset_uuid=ds.uuid, mode=mode, rules=rules, created_by=access.p.uid)
        self._s.add(rule)
        await self._s.flush()
        ds.latest_process_rule_uuid = rule.uuid

        max_pos = int(
            await self._s.scalar(
                select(func.coalesce(func.max(Document.position), 0)).where(
                    Document.dataset_uuid == ds.uuid
                )
            )
            or 0
        )
        batch = uuid4().hex
        docs: list[Document] = []
        for i, (doc_uuid, f, ext, key, mime) in enumerate(staged, start=1):
            doc = Document(
                uuid=doc_uuid,
                dataset_uuid=ds.uuid,
                process_rule_uuid=rule.uuid,
                batch=batch,
                position=max_pos + i,
                data_source_type="upload_file",
                data_source_info={
                    "object_key": key,
                    "filename": f.filename,
                    "size": len(f.data),
                    "mime": mime,
                    "extension": ext,
                },
                file_size=len(f.data),
                content_hash=hashlib.sha256(f.data).hexdigest(),
                name=f.filename[:255],
                doc_form=doc_form,
                indexing_status=IndexingStatus.WAITING,
                doc_metadata=doc_metadata,
                valid_from=valid_from,
                valid_to=valid_to,
                created_by=access.p.uid,
            )
            if old is not None:
                doc.join_version(old)
            self._s.add(doc)
            docs.append(doc)
        await self._s.commit()
        bulk = len(docs) > self._rt.settings.ingest_bulk_threshold
        for d in docs:
            self._rt.dispatcher.indexing(str(d.uuid), bulk=bulk)
        return batch, docs

    async def duplicate_hints(self, ds_uuid: UUID, docs: list[Document]) -> list[dict[str, Any]]:
        """刚传的文档里，内容和库里已有的（含同一批里排在前面的）完全相同的：
        → [{document_id, document_name, same_as: [{id, name}]}]。不拦，让上传的人决定删不删。

        同一份内容两篇都在库里，检索时会白占一个名额（分段与检索评估 2026-12-15：JavaGuide 的
        Async.md 和 async.md）。只比完全相同的文件（原文件的 sha256）。
        """
        hashes = {d.content_hash for d in docs if d.content_hash}
        if not hashes:
            return []
        rows = (
            await self._s.execute(
                select(Document.uuid, Document.name, Document.content_hash, Document.position)
                .where(
                    Document.dataset_uuid == ds_uuid,
                    Document.content_hash.in_(hashes),
                    Document.is_current.is_(True),
                )
                .order_by(Document.position)
            )
        ).all()
        out = []
        for d in docs:
            same = [
                {"id": str(u), "name": name}
                for u, name, h, pos in rows
                if h == d.content_hash and u != d.uuid and pos < d.position
            ]
            if same:
                out.append({"document_id": str(d.uuid), "document_name": d.name, "same_as": same})
        return out

    async def version_hints(self, ds_uuid: UUID, docs: list[Document]) -> list[dict[str, Any]]:
        """刚传的文档里，名字和库里的只差年份、年份更新的（「差旅制度2026版」对「差旅制度2025版」）：
        → [{document_id, document_name, older: [{id, name}]}]，让上传的人确认是不是新版本。

        用户按「2025版.docx」这样一份份上传时不会去设「新版本」，旧版一直是当前版本，检索时常排在
        新版前面（多人验证 2026-12-14 #10）。同一批里有同名的几年，只给最新那份提示。
        """
        mine: dict[str, tuple[Document, int]] = {}
        for d in docs:
            key = version_key(d.name)
            if key is None or d.version_group is not None:  # 上传时已指定了取代谁
                continue
            if key[0] not in mine or key[1] > mine[key[0]][1]:
                mine[key[0]] = (d, key[1])
        if not mine:
            return []
        rows = await self._s.execute(
            select(Document.uuid, Document.name).where(
                Document.dataset_uuid == ds_uuid, Document.is_current.is_(True)
            )
        )
        older: dict[str, list[dict[str, str]]] = {}
        for uuid, name in rows.all():
            key = version_key(name)
            if key is not None and key[0] in mine and key[1] < mine[key[0]][1]:
                older.setdefault(key[0], []).append({"id": str(uuid), "name": name})
        return [
            {"document_id": str(d.uuid), "document_name": d.name, "older": older[base]}
            for base, (d, _year) in mine.items()
            if base in older
        ]

    async def supersede(
        self, access: DatasetAccess, pairs: dict[UUID, list[UUID]]
    ) -> dict[UUID, list[Document]]:
        """把已经传上来的文档设为旧文档的新版本（同上传时指定 supersedes，只是事后补设）。

        pairs：新文档 → 它取代的几份旧版本，一次可以设多份。旧版本各自有版本组的并成一组。
        文档已入库完成的现在就取代；还在入库的，入库完成时取代。→ 每份新文档取代掉的旧版本。
        """
        access.require_write()
        named = [*pairs, *(o for olds in pairs.values() for o in olds)]
        if not all(pairs.values()) or len(named) != len(set(named)):
            raise Invalid("请选择要被取代的旧版本：不能是它自己，一份旧文档只能被一份新文档取代")
        rows = await self._s.scalars(
            select(Document).where(
                Document.uuid.in_(named), Document.dataset_uuid == access.ds.uuid
            )
        )
        docs = {d.uuid: d for d in rows}
        if len(docs) != len(named):
            raise NotFound("文档不存在，可能刚被删除")

        merged: dict[UUID, UUID] = {}  # 并进来的版本组 → 并到哪一组
        owner: dict[UUID, UUID] = {}  # 版本组 → 哪份新文档的
        for new_uuid, old_uuids in pairs.items():
            doc, olds = docs[new_uuid], [docs[u] for u in old_uuids]
            groups = [d.version_group for d in (doc, *olds) if d.version_group is not None]
            if any(owner.setdefault(g, new_uuid) != new_uuid for g in groups):
                raise Invalid("选中的文档里有几份本来就是同一份文档的不同版本，请分开设置")
            group = groups[0] if groups else olds[0].uuid
            merged |= {g: group for g in groups if g != group}
            for d in (doc, *olds):
                d.version_group = group
            if doc.doc_metadata is None:
                doc.doc_metadata = next(
                    (o.doc_metadata for o in olds if o.doc_metadata is not None), None
                )
        if merged:
            await self._s.execute(
                update(Document)
                .where(Document.version_group.in_(merged))
                .values(version_group=case(merged, value=Document.version_group))
            )
        await self._s.flush()

        done = [docs[u] for u in pairs if docs[u].indexing_status == IndexingStatus.COMPLETED]
        retired = await supersede(self._s, done)
        await sync_doc_payloads(self._s, self._rt, access.ds, [*retired, *(docs[u] for u in pairs)])
        by_group: dict[UUID | None, list[Document]] = {}
        for old in retired:
            by_group.setdefault(old.version_group, []).append(old)
        return {u: by_group.get(docs[u].version_group, []) for u in pairs}

    async def resegment(
        self, access: DatasetAccess, doc: Document, process_rule: dict[str, Any] | None
    ) -> tuple[str, list[Document]]:
        """重新分段：用原文件、新规则入库一个新版本（supersedes）。

        新版本入库完成后才取代旧版本 —— 处理完之前旧的分段照常能查；元数据、权限、生效区间沿用。
        """
        access.require_write()
        if doc.data_source_type != "upload_file":
            raise Invalid("只有上传的文件可以重新分段")
        if doc.indexing_status not in (IndexingStatus.COMPLETED, IndexingStatus.ERROR):
            raise Conflict("文档还在处理，处理完再重新分段")
        info = doc.data_source_info
        data = await asyncio.to_thread(self._rt.storage.get, info["object_key"])
        batch, docs = await self.upload(
            access,
            [UploadFile(info["filename"], data, info.get("mime"))],
            process_rule=process_rule,
            attrs={
                "supersedes": doc.uuid,
                "valid_from": doc.valid_from.isoformat() if doc.valid_from else None,
                "valid_to": doc.valid_to.isoformat() if doc.valid_to else None,
            },
        )
        docs[0].name = doc.name
        await self._s.commit()
        return batch, docs

    # ------------------------------------------------------------------ 状态

    async def pause(self, access: DatasetAccess, doc: Document) -> Document:
        access.require_write()
        if doc.indexing_status not in UNFINISHED:
            raise Conflict("只有入库中的文档可以暂停")
        await self._rt.redis.set(pause_key(doc.uuid), "1")
        doc.paused_by = access.p.uid
        doc.paused_at = utcnow()
        if doc.indexing_status == IndexingStatus.WAITING:
            doc.indexing_status = IndexingStatus.PAUSED
        return doc

    async def resume(self, access: DatasetAccess, doc: Document) -> Document:
        access.require_write()
        if doc.indexing_status not in (IndexingStatus.PAUSED, *UNFINISHED):
            raise Conflict("只有已暂停的文档可以恢复")
        await self._rt.redis.delete(pause_key(doc.uuid))
        doc.indexing_status = IndexingStatus.WAITING
        doc.paused_at = None
        doc.paused_by = None
        await self._s.commit()
        self._rt.dispatcher.indexing(str(doc.uuid))
        return doc

    async def retry(self, access: DatasetAccess, docs: list[Document]) -> list[Document]:
        access.require_write()
        for doc in docs:
            if doc.indexing_status != IndexingStatus.ERROR:
                raise Conflict(f"文档「{doc.name}」不是失败状态，不需要重试")
        await self._rt.redis.delete(*(pause_key(doc.uuid) for doc in docs))
        for doc in docs:
            doc.indexing_status = IndexingStatus.WAITING
            doc.error = None
        await self._s.commit()
        for d in docs:
            self._rt.dispatcher.indexing(str(d.uuid))
        return docs

    async def set_status(self, access: DatasetAccess, docs: list[Document], action: str) -> None:
        access.require_write()
        for doc in docs:
            if action == "enable":
                doc.enabled = True
            elif action == "disable":
                doc.enabled = False
            elif action == "archive":
                doc.archived = True
            elif action == "un_archive":
                doc.archived = False
            else:
                raise Invalid(f"未知操作：{action}")
        await self._s.flush()
        await sync_doc_payloads(self._s, self._rt, access.ds, docs)

    async def rename(self, access: DatasetAccess, doc: Document, name: str) -> Document:
        access.require_write()
        name = name.strip()
        if not name:
            raise Invalid("文档名称不能为空")
        doc.name = name[:255]
        return doc

    async def delete(self, access: DatasetAccess, docs: list[Document]) -> None:
        """删一批文档：向量、分段、文档行各删一次，文件放最后。

        ★ 文件最后删：前面哪一步失败整个事务回滚时文件还在。删文件失败只记日志，残留不影响结果。
        """
        access.require_write()
        ids = [doc.uuid for doc in docs]
        await pause_documents(self._rt.redis, ids, ttl_s=_DELETED_PAUSE_S)
        # 逐个：一个库最多两三个索引版本，每个版本是一个 collection
        for store in await stores(self._s, self._rt, access.ds):
            await store.delete_by_documents([str(u) for u in ids])
        await self._s.execute(delete(ChildChunk).where(ChildChunk.document_uuid.in_(ids)))
        await self._s.execute(delete(Segment).where(Segment.document_uuid.in_(ids)))
        await self._s.execute(delete(Document).where(Document.uuid.in_(ids)))
        prefixes = [f"{access.ds.storage_prefix}/{u}/" for u in ids]
        try:
            await asyncio.to_thread(self._rt.storage.delete_prefixes, prefixes)
        except Exception:
            logger.warning("删除原文件失败：%s", prefixes, exc_info=True)

    async def many(self, access: DatasetAccess, document_uuids: list[UUID]) -> list[Document]:
        if not document_uuids:
            raise Invalid("请选择文档")
        rows = (
            await self._s.scalars(
                select(Document).where(
                    Document.dataset_uuid == access.ds.uuid, Document.uuid.in_(document_uuids)
                )
            )
        ).all()
        if len(rows) != len(set(document_uuids)):
            raise NotFound("部分文档不存在")
        return list(rows)
