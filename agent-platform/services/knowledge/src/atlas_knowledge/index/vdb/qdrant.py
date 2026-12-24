"""Qdrant 实现（doc/atlas-rag-design.html §8.2；
共用表见 doc/design/knowledge-shared-collection-design.html）。

共用表       一个企业、一个向量模型一张，按 index_version 分区：每个分区自己建索引图，不建整张表的
             大图；向量压成 8 位整数放内存，原始向量放磁盘
自己的表     kb_{dataset_uuid_hex}[_v{版本}]，共用之前建的版本
向量         dense（cosine）+ 稀疏 bm25（IDF modifier）—— 同一个 point，混合检索不用两个存储
payload 索引 document_uuid、segment_uuid、enabled、doc_ok、kind、is_current、
             valid_from、valid_to；meta.* 按知识库的元数据字段定义另建（ensure_index）

★ 共用表里的 point id 由（索引版本，分段或子块的 uuid）算出来：同一个模型重新分段、换位置时，新旧
  版本在同一张表里，直接用分段 uuid 会互相覆盖。换算只在这一层做，进出这个类的 id 一律是分段、
  子块的 uuid。
★ 每次读、改、删都带上分区条件（_scope 或按版本算出来的 id），只在这个文件里拼。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Any
from uuid import UUID, uuid5

from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from .base import Hit, VectorPoint, VectorStore

__all__ = ["QdrantStore", "QueryBatch"]

logger = logging.getLogger(__name__)

DENSE = "dense"
SPARSE = "bm25"


_INDEX_TYPES: dict[str, Any] = {
    "keyword": models.PayloadSchemaType.KEYWORD,
    "float": models.PayloadSchemaType.FLOAT,
    "bool": models.PayloadSchemaType.BOOL,
    "datetime": models.PayloadSchemaType.DATETIME,
    # 分区字段：同一个值的点放在一起存，各建各的索引图
    "tenant": models.KeywordIndexParams(type=models.KeywordIndexType.KEYWORD, is_tenant=True),
}
_BASE_INDEXES = (
    ("document_uuid", "keyword"),
    ("segment_uuid", "keyword"),
    ("enabled", "bool"),
    ("doc_ok", "bool"),
    ("kind", "keyword"),
    ("is_current", "bool"),
    ("valid_from", "float"),
    ("valid_to", "float"),
)


#: 共用表的分区字段（索引版本的 uuid），和换算前的 point id。只在这一层里用，不往上带
PARTITION = "index_version"
POINT = "point"

#: 压缩向量粗排取几倍的候选，再用原始向量精排
_OVERSAMPLING = 2.0


def _flags_filter(document_uuids: list[str] | None, conditions: Any = None) -> models.Filter:
    """conditions：检索层拼好的附加过滤（qdrant Filter：权限、版本时效、元数据），
    与开关过滤取与。"""
    must: list[Any] = [
        models.FieldCondition(key="enabled", match=models.MatchValue(value=True)),
        models.FieldCondition(key="doc_ok", match=models.MatchValue(value=True)),
    ]
    if document_uuids is not None:
        must.append(
            models.FieldCondition(key="document_uuid", match=models.MatchAny(any=document_uuids))
        )
    if conditions is not None:
        must.append(conditions)
    return models.Filter(must=must)


#: 一次批量更新最多带几个操作
_OPS_BATCH = 256


def _doc_filter(document_uuids: list[str]) -> models.Filter:
    return models.Filter(
        must=[models.FieldCondition(key="document_uuid", match=models.MatchAny(any=document_uuids))]
    )


class QdrantStore(VectorStore):
    def __init__(
        self,
        client: AsyncQdrantClient,
        collection: str,
        known: set[str] | None = None,
        *,
        partition: str | None = None,
        indexed: dict[str, set[str]] | None = None,
        batch: QueryBatch | None = None,
    ) -> None:
        """known：进程内确认存在过的 collection；indexed：各 collection 已经建好的 payload 索引
        （VectorFactory 共享一份）。batch：检索和别的库合成一次请求。"""
        super().__init__(collection, partition)
        self._c = client
        self._known = known if known is not None else set()
        self._indexed = indexed if indexed is not None else {}
        self._batch = batch

    # ───────────────────────────── 分区

    def _pid(self, uuid: str) -> str:
        """分段、子块的 uuid → 表里的 point id。"""
        return uuid if self.partition is None else str(uuid5(UUID(self.partition), uuid))

    def _scope(self, inner: models.Filter | None = None) -> models.Filter:
        """加上「只看这个版本」。自己的表：没有别的条件就是整张表。"""
        if self.partition is None:
            return inner or models.Filter()
        own = models.FieldCondition(key=PARTITION, match=models.MatchValue(value=self.partition))
        return models.Filter(must=[own] if inner is None else [own, inner])

    def _pack(self, p: VectorPoint) -> dict[str, Any]:
        if self.partition is None:
            return p.payload
        return {**p.payload, PARTITION: self.partition, POINT: p.id}

    def _chosen(self, uuids: list[str]) -> models.Filter:
        """按 id 选点的条件。★ 改 payload 用它，不直接给 id：构建中的版本还没有的点，直接给 id 会
        报「没有这个点」，按条件选就是跳过。"""
        return models.Filter(must=[models.HasIdCondition(has_id=[self._pid(u) for u in uuids])])

    def _unpack(self, row: Any) -> tuple[str, dict[str, Any]]:
        """表里的一行 →（分段、子块的 uuid，去掉分区字段的 payload）。"""
        payload = dict(row.payload or {})
        payload.pop(PARTITION, None)
        return str(payload.pop(POINT, row.id)), payload

    # ───────────────────────────── 建表

    async def create(self, dim: int) -> bool:
        made = await self._create(dim)
        if made or self.shared:
            # ★ 共用表每次都核对（查过的记在进程内）：建表的进程建到一半没了，缺的索引由下一个补上，
            #   不然整个企业的检索一直是全量扫描
            # 逐个：Qdrant 一次只能建一个字段的索引；已经有的跳过
            for key, kind in ((PARTITION, "tenant"), *_BASE_INDEXES)[not self.shared :]:
                await self.ensure_index(key, kind)
        return made

    async def _create(self, dim: int) -> bool:
        if await self._c.collection_exists(self.collection):
            return False
        dense = models.VectorParams(size=dim, distance=models.Distance.COSINE)
        options: dict[str, Any] = {}
        if self.shared:
            dense.on_disk = True
            options = {
                # m = 0 不建整张表的大图；payload_m：分区字段的每个值各建一张
                "hnsw_config": models.HnswConfigDiff(m=0, payload_m=16),
                "quantization_config": models.ScalarQuantization(
                    scalar=models.ScalarQuantizationConfig(
                        type=models.ScalarType.INT8, quantile=0.99, always_ram=True
                    )
                ),
            }
        try:
            await self._c.create_collection(
                self.collection,
                vectors_config={DENSE: dense},
                sparse_vectors_config={
                    SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)
                },
                **options,
            )
        except Exception:
            # ★ 新库的头几篇同时入库（worker 多进程），别的进程刚建好：当作已存在。原先回 409，
            #   那篇文档入库失败要手动重试（多人验证 2026-12-14 #4）
            if await self._c.collection_exists(self.collection):
                return False
            raise
        return True

    async def ensure_index(self, key: str, kind: str) -> None:
        """★ 共用表里几个库可以有同名、类型不同的元数据字段，索引只能有一种：先建的为准。别的库按它
        过滤结果照样对，只是用不上索引，在自己的分区里逐个比。"""
        if key in self._indexed.get(self.collection, ()):
            return
        if not await self._c.collection_exists(self.collection):
            return
        info = await self._c.get_collection(self.collection)
        done = self._indexed.setdefault(self.collection, set())
        done.update(info.payload_schema or {})
        if key in done:
            return
        await self._c.create_payload_index(
            self.collection, key, field_schema=_INDEX_TYPES[kind], wait=True
        )
        done.add(key)

    # ───────────────────────────── 写

    async def add(self, points: list[VectorPoint]) -> None:
        if not points:
            return
        await self._c.upsert(
            self.collection,
            points=[
                models.PointStruct(
                    id=self._pid(p.id),
                    vector={
                        DENSE: p.dense,
                        SPARSE: models.SparseVector(
                            indices=p.sparse_indices, values=p.sparse_values
                        ),
                    },
                    payload=self._pack(p),
                )
                for p in points
            ],
            wait=True,
        )

    async def delete_by_ids(self, ids: list[str]) -> None:
        if ids and await self._c.collection_exists(self.collection):
            await self._c.delete(
                self.collection,
                points_selector=models.PointIdsList(points=[self._pid(i) for i in ids]),
                wait=True,
            )

    async def delete_by_documents(self, document_uuids: list[str]) -> None:
        if document_uuids and await self._c.collection_exists(self.collection):
            await self._c.delete(
                self.collection,
                points_selector=models.FilterSelector(
                    filter=self._scope(_doc_filter(document_uuids))
                ),
                wait=True,
            )

    async def delete(self) -> None:
        if self.shared:
            if await self._c.collection_exists(self.collection):
                await self._c.delete(
                    self.collection,
                    points_selector=models.FilterSelector(filter=self._scope()),
                    wait=True,
                )
            return
        self._known.discard(self.collection)
        self._indexed.pop(self.collection, None)
        if await self._c.collection_exists(self.collection):
            await self._c.delete_collection(self.collection)

    async def set_enabled(self, ids: list[str], enabled: bool) -> None:
        # 构建中的版本可能还没建表
        if ids and await self._c.collection_exists(self.collection):
            await self._c.set_payload(
                self.collection,
                payload={"enabled": enabled},
                points=self._chosen(ids),
                wait=True,
            )

    async def set_doc_payloads(self, payloads: dict[str, dict[str, Any]]) -> None:
        ops: list[models.UpdateOperation] = []
        for document_uuid, payload in payloads.items():
            own = self._scope(_doc_filter([document_uuid]))
            keep = {k: v for k, v in payload.items() if v is not None}
            if keep:
                ops.append(
                    models.SetPayloadOperation(
                        set_payload=models.SetPayload(payload=keep, filter=own)
                    )
                )
            # 值为 None 的键（如取消生效区间）删掉：检索按「没有这个键」处理
            gone = [k for k, v in payload.items() if v is None]
            if gone:
                ops.append(
                    models.DeletePayloadOperation(
                        delete_payload=models.DeletePayload(keys=gone, filter=own)
                    )
                )
        await self._update(ops)

    async def _scroll(self, inner: models.Filter | None = None, **kwargs: Any) -> list[Any]:
        """这个版本里符合条件的全部 point。"""
        if not await self._c.collection_exists(self.collection):
            return []
        out: list[Any] = []
        offset = None
        while True:
            rows, offset = await self._c.scroll(
                self.collection, scroll_filter=self._scope(inner), offset=offset, **kwargs
            )
            out.extend(rows)
            if offset is None:
                return out

    async def point_ids(self) -> list[str]:
        fields = [POINT] if self.shared else False
        rows = await self._scroll(limit=1000, with_payload=fields, with_vectors=False)
        return [self._unpack(r)[0] for r in rows]

    async def points_of(self, document_uuid: str) -> list[VectorPoint]:
        out: list[VectorPoint] = []
        # 带向量，一个点十几 KB：一页少取一些
        for r in await self._scroll(
            _doc_filter([document_uuid]), limit=128, with_payload=True, with_vectors=True
        ):
            uuid, payload = self._unpack(r)
            sparse = r.vector.get(SPARSE)
            out.append(
                VectorPoint(
                    id=uuid,
                    dense=list(r.vector[DENSE]),
                    sparse_indices=list(sparse.indices) if sparse else [],
                    sparse_values=list(sparse.values) if sparse else [],
                    payload=payload,
                )
            )
        return out

    async def points_missing(self, key: str, fields: list[str]) -> list[Hit]:
        missing = models.Filter(
            must=[models.IsEmptyCondition(is_empty=models.PayloadField(key=key))]
        )
        if self.shared:
            fields = [*fields, POINT]
        rows = await self._scroll(missing, limit=1000, with_payload=fields, with_vectors=False)
        return [Hit(id=u, score=0.0, payload=body) for u, body in map(self._unpack, rows)]

    async def set_payloads(self, payloads: dict[str, dict[str, Any]]) -> None:
        await self._update(
            [
                models.SetPayloadOperation(
                    set_payload=models.SetPayload(payload=body, filter=self._chosen([pid]))
                )
                for pid, body in payloads.items()
            ]
        )

    async def _update(self, ops: Sequence[models.UpdateOperation]) -> None:
        """一次请求带一批操作，按给的顺序执行。"""
        if not ops or not await self._c.collection_exists(self.collection):
            return
        for i in range(0, len(ops), _OPS_BATCH):
            await self._c.batch_update_points(
                self.collection, update_operations=ops[i : i + _OPS_BATCH], wait=True
            )

    async def _known_exists(self) -> bool:
        """检索前的存在判断：确认存在过就记在进程内（每次检索少一次往返，60 个库就少 60 次）。
        本进程删 collection 时移除；别的进程删的，查询时回 404 再移除（_query）。"""
        if self.collection in self._known:
            return True
        if await self._c.collection_exists(self.collection):
            self._known.add(self.collection)
            return True
        return False

    async def _query(self, **kwargs: Any) -> list[Hit]:
        """只读查询；collection 已被别的进程删掉时当空结果。"""
        if self._batch is not None:
            points = await self._batch.query(self.collection, **kwargs)
        else:
            res = await _read(
                self.collection,
                self._known,
                lambda: self._c.query_points(self.collection, **kwargs),
            )
            points = res.points if res is not None else []
        hits: list[Hit] = []
        for p in points:
            uuid, payload = self._unpack(p)
            vector = (p.vector or {}).get(DENSE) if isinstance(p.vector, dict) else None
            hits.append(Hit(id=uuid, score=float(p.score), payload=payload, vector=vector))
        return hits

    async def search_by_vector(
        self,
        vector: list[float],
        *,
        top_k: int,
        score_threshold: float | None = None,
        document_uuids: list[str] | None = None,
        conditions: Any = None,
        with_vectors: bool = True,
    ) -> list[Hit]:
        if self._batch is None and not await self._known_exists():
            return []
        params: dict[str, Any] = {}
        if self.shared:
            # 用压缩的向量粗排，再用原始向量精排：分数是原始向量的余弦，和不压缩时一样
            params["search_params"] = models.SearchParams(
                quantization=models.QuantizationSearchParams(
                    rescore=True, oversampling=_OVERSAMPLING
                )
            )
        return await self._query(
            query=vector,
            using=DENSE,
            limit=top_k,
            score_threshold=score_threshold,
            query_filter=self._scope(_flags_filter(document_uuids, conditions)),
            with_payload=True,
            with_vectors=[DENSE] if with_vectors else False,
            **params,
        )

    async def search_by_full_text(
        self,
        indices: list[int],
        values: list[float],
        *,
        top_k: int,
        document_uuids: list[str] | None = None,
        conditions: Any = None,
    ) -> list[Hit]:
        if not indices or (self._batch is None and not await self._known_exists()):
            return []
        return await self._query(
            query=models.SparseVector(indices=indices, values=values),
            using=SPARSE,
            limit=top_k,
            query_filter=self._scope(_flags_filter(document_uuids, conditions)),
            with_payload=True,
            with_vectors=[DENSE],
        )

    async def vectors(self, ids: list[str]) -> dict[str, list[float]]:
        if not ids:
            return {}
        back = {self._pid(i): i for i in ids}
        rows = await self._c.retrieve(
            self.collection, ids=list(back), with_vectors=[DENSE], with_payload=False
        )
        out: dict[str, list[float]] = {}
        for r in rows:
            if isinstance(r.vector, dict) and DENSE in r.vector:
                out[back[str(r.id)]] = list(r.vector[DENSE])  # type: ignore[arg-type]
        return out


async def _read(collection: str, known: set[str], call: Callable[[], Awaitable[Any]]) -> Any:
    """只读请求：连接被断开（对端关了空闲连接、网络抖动）时立即重试一次；collection 已被别的进程删掉
    时返回 None。

    ★ 原先一次读断就整个检索 500 并打堆栈（多知识集压测 2026-12-15）。
    """
    for attempt in (1, 2):
        try:
            return await call()
        except ResponseHandlingException as exc:  # qdrant-client 把连接错误包在这里面
            if attempt == 2:
                raise
            logger.warning("向量库读失败，重试一次：%s %s", collection, exc)
        except UnexpectedResponse as exc:
            if exc.status_code == 404:
                known.discard(collection)
                return None
            raise
    raise AssertionError("走不到这里")


#: 一次批量查询最多带几个
_QUERY_BATCH = 128


class QueryBatch:
    """把同时发起的查询按表合成批量请求：查一个知识集的几十个库，用到几个向量模型就发几次。

    ★ 调用方照旧一个库一个库地并发查（各用各的检索方式、门槛，环节照旧分开记），合并在这里做：
      第一个查询进来时约好发送，等同一轮的都进来了一起发，不另外计时等待。
    """

    def __init__(self, client: AsyncQdrantClient, known: set[str]) -> None:
        self._c = client
        self._known = known
        self._waiting: dict[str, list[tuple[models.QueryRequest, asyncio.Future[Any]]]] = {}
        self._count = 0
        self._scheduled = False
        self._tasks: set[asyncio.Task[None]] = set()

    async def query(self, collection: str, **kwargs: Any) -> list[Any]:
        """参数同 AsyncQdrantClient.query_points。→ 命中的 point。"""
        request = models.QueryRequest(
            query=kwargs["query"],
            using=kwargs["using"],
            filter=kwargs["query_filter"],
            params=kwargs.get("search_params"),
            score_threshold=kwargs.get("score_threshold"),
            limit=kwargs["limit"],
            with_payload=kwargs["with_payload"],
            with_vector=kwargs["with_vectors"],
        )
        done: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._waiting.setdefault(collection, []).append((request, done))
        self._count += 1
        if not self._scheduled:
            self._scheduled = True
            task = asyncio.create_task(self._flush())
            self._tasks.add(task)  # 事件循环只留弱引用
            task.add_done_callback(self._tasks.discard)
        return await done  # type: ignore[no-any-return]

    async def _flush(self) -> None:
        # 让出几轮：并发的各路都走到自己的查询。没有新的进来就发
        seen = -1
        while seen != self._count:
            seen = self._count
            for _ in range(3):
                await asyncio.sleep(0)
        waiting, self._waiting, self._scheduled = self._waiting, {}, False
        # 逐个：一张表一次请求（一次带很多个查询），几张表同时发
        await asyncio.gather(
            *(
                self._send(collection, items[i : i + _QUERY_BATCH])
                for collection, items in waiting.items()
                for i in range(0, len(items), _QUERY_BATCH)
            )
        )

    async def _send(
        self, collection: str, items: list[tuple[models.QueryRequest, asyncio.Future[Any]]]
    ) -> None:
        try:
            found = None
            if collection in self._known or await self._c.collection_exists(collection):
                self._known.add(collection)
                requests = [r for r, _ in items]
                found = await _read(
                    collection,
                    self._known,
                    lambda: self._c.query_batch_points(collection, requests=requests),
                )
            points = [r.points for r in found] if found is not None else [[] for _ in items]
        except Exception as exc:
            for _, done in items:
                if not done.done():
                    done.set_exception(exc)
            return
        for (_, done), mine in zip(items, points, strict=True):
            if not done.done():  # 等它的那一路已经取消了
                done.set_result(mine)
