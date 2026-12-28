from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from typing import Any, Protocol
from uuid import UUID, uuid5

import httpx
from pydantic_core import from_json, to_json
from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from .base import Hit, VectorPoint, VectorStore

__all__ = ["QdrantSearch", "QdrantStore", "QueryBatch", "Searches"]

logger = logging.getLogger(__name__)

DENSE = "dense"
SPARSE = "bm25"


_INDEX_TYPES: dict[str, Any] = {
    "keyword": models.PayloadSchemaType.KEYWORD,
    "float": models.PayloadSchemaType.FLOAT,
    "bool": models.PayloadSchemaType.BOOL,
    "datetime": models.PayloadSchemaType.DATETIME,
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


PARTITION = "index_version"
POINT = "point"

_OVERSAMPLING = 2.0


def _flags_filter(document_uuids: list[str] | None, conditions: Any = None) -> models.Filter:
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
        super().__init__(collection, partition)
        self._c = client
        self._known = known if known is not None else set()
        self._indexed = indexed if indexed is not None else {}
        self._batch = batch

    def _pid(self, uuid: str) -> str:
        return uuid if self.partition is None else str(uuid5(UUID(self.partition), uuid))

    def _scope(self, inner: models.Filter | None = None) -> models.Filter:
        if self.partition is None:
            return inner or models.Filter()
        own = models.FieldCondition(key=PARTITION, match=models.MatchValue(value=self.partition))
        return models.Filter(must=[own] if inner is None else [own, inner])

    def _pack(self, p: VectorPoint) -> dict[str, Any]:
        if self.partition is None:
            return p.payload
        return {**p.payload, PARTITION: self.partition, POINT: p.id}

    def _chosen(self, uuids: list[str]) -> models.Filter:
        return models.Filter(must=[models.HasIdCondition(has_id=[self._pid(u) for u in uuids])])

    def _unpack(self, row: Any) -> tuple[str, dict[str, Any]]:
        return _own_id(row.id, dict(row.payload or {}))

    async def create(self, dim: int) -> bool:
        made = await self._create(dim)
        if made or self.shared:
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
            if await self._c.collection_exists(self.collection):
                return False
            raise
        return True

    async def ensure_index(self, key: str, kind: str) -> None:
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
            gone = [k for k, v in payload.items() if v is None]
            if gone:
                ops.append(
                    models.DeletePayloadOperation(
                        delete_payload=models.DeletePayload(keys=gone, filter=own)
                    )
                )
        await self._update(ops)

    async def _scroll(self, inner: models.Filter | None = None, **kwargs: Any) -> list[Any]:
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
        if not ops or not await self._c.collection_exists(self.collection):
            return
        for i in range(0, len(ops), _OPS_BATCH):
            await self._c.batch_update_points(
                self.collection, update_operations=ops[i : i + _OPS_BATCH], wait=True
            )

    async def _query(self, **search: Any) -> list[Hit]:
        assert self._batch is not None
        wanted = {k: v for k, v in search.items() if v is not None}
        hits: list[Hit] = []
        for p in await self._batch.query(self.collection, wanted):
            uuid, payload = _own_id(p["id"], p.get("payload") or {})
            vector = (p.get("vector") or {}).get(DENSE)
            hits.append(Hit(id=uuid, score=float(p["score"]), payload=payload, vector=vector))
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
        params = {"quantization": {"rescore": True, "oversampling": _OVERSAMPLING}}
        hits = await self._query(
            query=vector,
            using=DENSE,
            limit=top_k,
            score_threshold=score_threshold,
            filter=self._scope(_flags_filter(document_uuids, conditions)),
            params=params if self.shared else None,
            with_payload=True,
            with_vector=[DENSE] if with_vectors else False,
        )
        for h in hits:
            h.similarity = h.score
        return hits

    async def search_by_full_text(
        self,
        indices: list[int],
        values: list[float],
        *,
        top_k: int,
        document_uuids: list[str] | None = None,
        conditions: Any = None,
    ) -> list[Hit]:
        if not indices:
            return []
        return await self._query(
            query={"indices": indices, "values": values},
            using=SPARSE,
            limit=top_k,
            filter=self._scope(_flags_filter(document_uuids, conditions)),
            with_payload=True,
            with_vector=[DENSE],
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


def _own_id(point_id: Any, payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    payload.pop(PARTITION, None)
    return str(payload.pop(POINT, point_id)), payload


class Searches(Protocol):
    async def __call__(
        self, collection: str, searches: list[dict[str, Any]]
    ) -> list[list[dict[str, Any]]]: ...

    async def aclose(self) -> None: ...


class QdrantSearch:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def __call__(
        self, collection: str, searches: list[dict[str, Any]]
    ) -> list[list[dict[str, Any]]]:
        try:
            r = await self._http.post(
                f"/collections/{collection}/points/query/batch",
                content=to_json({"searches": searches}, exclude_none=True),
                headers={"Content-Type": "application/json"},
            )
        except httpx.TransportError as exc:
            raise ResponseHandlingException(exc) from exc
        if r.status_code != httpx.codes.OK:
            raise UnexpectedResponse.for_response(r)
        return [found["points"] for found in from_json(r.content)["result"]]

    async def aclose(self) -> None:
        await self._http.aclose()


_QUERY_BATCH = 128


class QueryBatch:
    def __init__(self, client: AsyncQdrantClient, known: set[str], search: Searches) -> None:
        self._c = client
        self._known = known
        self._search = search
        self._waiting: dict[str, list[tuple[dict[str, Any], asyncio.Future[Any]]]] = {}
        self._count = 0
        self._scheduled = False
        self._tasks: set[asyncio.Task[None]] = set()

    async def query(self, collection: str, search: dict[str, Any]) -> list[dict[str, Any]]:
        done: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._waiting.setdefault(collection, []).append((search, done))
        self._count += 1
        if not self._scheduled:
            self._scheduled = True
            task = asyncio.create_task(self._flush())
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        return await done

    async def _flush(self) -> None:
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
        self, collection: str, items: list[tuple[dict[str, Any], asyncio.Future[Any]]]
    ) -> None:
        try:
            found = await self._found(collection, [search for search, _ in items])
        except Exception as exc:
            for _, done in items:
                if not done.done():
                    done.set_exception(exc)
            return
        for (_, done), mine in zip(items, found, strict=True):
            if not done.done():
                done.set_result(mine)

    async def _found(
        self, collection: str, searches: list[dict[str, Any]]
    ) -> list[list[dict[str, Any]]]:
        nothing: list[list[dict[str, Any]]] = [[] for _ in searches]
        if collection not in self._known:
            if not await self._c.collection_exists(collection):
                return nothing
            self._known.add(collection)
        for attempt in (1, 2):
            try:
                return await self._search(collection, searches)
            except ResponseHandlingException as exc:
                if attempt == 2:
                    raise
                logger.warning("向量库读失败，重试一次：%s %s", collection, exc)
            except UnexpectedResponse as exc:
                if exc.status_code == 404:
                    self._known.discard(collection)
                    return nothing
                raise
        raise AssertionError("走不到这里")
