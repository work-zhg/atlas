"""知识库服务测试的夹具。

★ 独立测试库 atlas_knowledge_test，不碰开发库（运行时那边的 clean_db 清掉过开发数据）。
★ Redis 用 12 号库，只清 kb: 前缀的键；Qdrant 用 qdrant-client 的内存模式；
  向量模型用确定性的假实现（字符 bigram 哈希），不下载模型；对象存储用内存字典。
★ 投递器只记录要入库的文档；测试显式调 run_indexing() 跑 runner —— 与 worker 执行的是同一段代码。
★ 多租户：每个用例默认在 TEST_TENANT 里（_in_test_tenant）；HTTP 请求由应用自己按请求头进入租户，
  客户端默认带 TEST_TENANT。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections import Counter
from collections.abc import AsyncIterator, Collection, Iterator, Sequence
from typing import Any
from uuid import UUID

import numpy as np
import pytest
from atlas_knowledge.db.session import get_engine, get_sessionmaker
from atlas_knowledge.settings import get_settings
from atlas_tenancy import TenantScope
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

TEST_DB = "atlas_knowledge_test"
_ADMIN_URL = "postgresql+asyncpg://atlas:atlas@localhost:5433/postgres"
TEST_URL = f"postgresql+asyncpg://atlas:atlas@localhost:5433/{TEST_DB}"
TEST_REDIS = "redis://localhost:6380/12"
#: 没指定租户的都在这个租户里
TEST_TENANT = "00000000-0000-0000-0000-00000000000a"
OTHER_TENANT = "00000000-0000-0000-0000-00000000000b"
#: 运营接口的签名密钥
OPS_KEY = "test-ops-key"
_TABLES = (
    "kb_knowledge_set",
    "kb_dataset",
    "kb_process_rule",
    "kb_document",
    "kb_segment",
    "kb_child_chunk",
    "kb_embedding_cache",
    "kb_query_log",
    "kb_retrieval",
    "kb_index_version",
    "kb_metadata_field",
    "kb_tenant_capacity",
    "kb_enhance_cache",
)


@pytest.fixture(scope="session", autouse=True)
def _test_env() -> Iterator[None]:
    overrides = {
        "ATLAS_KB_DATABASE_URL": TEST_URL,
        "ATLAS_KB_REDIS_URL": TEST_REDIS,
        "ATLAS_KB_OPS_API_KEY": OPS_KEY,
        # 测试库里有多租户之前留下的行时，迁移 k0009 把它们归到测试租户
        "TENANT_BACKFILL_UUID": TEST_TENANT,
    }
    saved = {k: os.environ.get(k) for k in overrides}
    os.environ.update(overrides)
    get_settings.cache_clear()
    # 入库巡检不在后台跑：用例显式调 StallSweeper（系统参数不读环境变量，直接改设置）
    get_settings().ingest_sweep_interval_s = 0

    async def _ensure() -> None:
        engine = create_async_engine(_ADMIN_URL, isolation_level="AUTOCOMMIT")
        async with engine.connect() as conn:
            exists = await conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": TEST_DB}
            )
            if not exists:
                await conn.execute(text(f"CREATE DATABASE {TEST_DB}"))
        await engine.dispose()

    asyncio.run(_ensure())
    from atlas_knowledge.__main__ import migrate

    migrate()
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()


class FakeEmbedding:
    """确定性的假向量：字符 bigram 哈希到 256 维再归一化。字面越像，余弦越高。"""

    provider = "fastembed"
    model = "fake-embedding"
    dim = 256

    def _vec(self, text: str) -> list[float]:
        v = np.zeros(self.dim, dtype=np.float64)
        s = text.lower()
        for i in range(len(s) - 1):
            h = int.from_bytes(hashlib.md5(s[i : i + 2].encode()).digest()[:4], "little")
            v[h % self.dim] += 1.0
        n = np.linalg.norm(v)
        return (v / n if n else v).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


class FakeReranker:
    """按查询与候选的公共字符数打分（够判断顺序就行）。"""

    model = "fake-reranker"

    def rerank(self, query: str, texts: list[str]) -> list[float]:
        q = set(query)
        return [len(q & set(t)) / (len(q) or 1) for t in texts]


class MemoryStorage:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put(self, key: str, data: bytes, content_type: str | None = None) -> None:
        self.objects[key] = data

    def get(self, key: str) -> bytes:
        return self.objects[key]

    def delete_prefixes(self, prefixes: Sequence[str]) -> int:
        keys = [k for k in self.objects if k.startswith(tuple(prefixes))]
        for k in keys:
            del self.objects[k]
        return len(keys)


class RecordingQueue:
    def __init__(self) -> None:
        self.queued: list[str] = []
        self.rebuilds: list[str] = []
        self.bulk: list[str] = []

    def indexing(self, document_uuid: str, *, bulk: bool = False) -> None:
        self.queued.append(document_uuid)
        if bulk:
            self.bulk.append(document_uuid)

    def rebuild_index(self, version_uuid: str) -> None:
        self.rebuilds.append(version_uuid)


_RANK = {"NONE": 0, "READ": 1, "WRITE": 2, "OWNER": 3}
_NAME = {v: k for k, v in _RANK.items()}


class FakeDataPermissions:
    """内存版用户中心数据权限（AtlasKnowledgeBase）。

    规则按用户中心简化：用户直授 + 部门授权（只有一个根部门 root，所有人都在里面）+ 全部数据
    授权（type_levels）；有效级别取最高；改授权须操作人有效级别为 OWNER；至少保留一个 OWNER。
    """

    def __init__(self) -> None:
        self.rows: dict[str, list[dict[str, Any]]] = {}
        #: 用户 → 对全部知识库的级别（数据编码级授权）
        self.type_levels: dict[str, str] = {}
        #: 各方法被调了几次（测「调用次数不随库数增长」）
        self.calls: Counter[str] = Counter()
        self._seq = 0

    def _own(self, user: str, data_id: str) -> int:
        hits = [
            _RANK[r["level"]]
            for r in self.rows.get(data_id, [])
            if r["subject_type"] == "dept" or r["subject_id"] == user
        ]
        return max(hits, default=0)

    def _eff(self, user: str, data_id: str) -> int:
        return max(self._own(user, data_id), _RANK[self.type_levels.get(user, "NONE")])

    async def levels(self, user_id: str, dataset_ids: Collection[str]) -> dict[str, str]:
        self.calls["levels"] += 1
        return {d: _NAME[self._eff(user_id, d)] for d in dataset_ids}

    async def accessible(self, user_id: str, min_level: str = "READ") -> tuple[dict[str, str], str]:
        out = {
            d: _NAME[self._eff(user_id, d)]
            for d in self.rows
            if self._eff(user_id, d) >= _RANK[min_level]
        }
        return out, self.type_levels.get(user_id, "NONE")

    def _upsert(self, data_id: str, grants: list[Any]) -> None:
        rows = self.rows.setdefault(data_id, [])
        for g in grants:
            row = next(
                (
                    r
                    for r in rows
                    if (r["subject_type"], r["subject_id"]) == (g.subject_type, g.subject_id)
                ),
                None,
            )
            if row is None:
                self._seq += 1
                rows.append(
                    {
                        "id": f"acl-{self._seq}",
                        "level": g.level,
                        "subject_type": g.subject_type,
                        "subject_id": g.subject_id,
                        "include_sub": g.include_sub,
                    }
                )
            else:
                row["level"], row["include_sub"] = g.level, g.include_sub

    def _guard(self, data_id: str) -> None:
        from atlas_knowledge.errors import Conflict

        if not any(r["level"] == "OWNER" for r in self.rows.get(data_id, [])):
            raise Conflict("至少保留一名可用的 Owner")

    def _require_owner(self, data_id: str, operator: str) -> None:
        from atlas_knowledge.errors import Forbidden

        if self._eff(operator, data_id) < _RANK["OWNER"]:
            raise Forbidden("只有 Owner 可以修改这条数据的授权")

    async def create(self, dataset_id: str, name: str, grants: list[Any]) -> None:
        assert dataset_id not in self.rows and any(g.level == "OWNER" for g in grants)
        self._upsert(dataset_id, grants)

    async def acl(self, dataset_id: str) -> list[dict[str, Any]]:
        return [
            {
                "id": r["id"],
                "permission": r["level"],
                "subject": {"type": r["subject_type"].upper(), "id": r["subject_id"]},
                "include_sub": r["include_sub"],
            }
            for r in self.rows.get(dataset_id, [])
        ]

    async def grant(self, dataset_id: str, operator: str, grants: list[Any]) -> None:
        self._require_owner(dataset_id, operator)
        self._upsert(dataset_id, grants)

    def _find(self, acl_id: str) -> tuple[str, dict[str, Any]]:
        return next((d, r) for d, rows in self.rows.items() for r in rows if r["id"] == acl_id)

    async def update(
        self, acl_id: str, operator: str, *, level: str | None, include_sub: bool | None
    ) -> None:
        data_id, row = self._find(acl_id)
        self._require_owner(data_id, operator)
        before = dict(row)
        if level:
            row["level"] = level
        if include_sub is not None:
            row["include_sub"] = include_sub
        try:
            self._guard(data_id)
        except Exception:
            row.update(before)
            raise

    async def revoke(self, acl_id: str, operator: str) -> None:
        data_id, row = self._find(acl_id)
        self._require_owner(data_id, operator)
        self.rows[data_id].remove(row)
        try:
            self._guard(data_id)
        except Exception:
            self.rows[data_id].append(row)
            raise

    async def rename(self, dataset_id: str, name: str) -> None:
        return None

    async def cleanup(self, dataset_id: str) -> None:
        self.rows.pop(dataset_id, None)


@pytest.fixture(autouse=True)
def _in_test_tenant() -> Iterator[None]:
    """直接调 service、runner 的用例默认在测试租户里。

    应用的每个请求会先清掉它，再按请求头进入。
    """
    with TenantScope.enter(UUID(TEST_TENANT)):
        yield


#: 用户中心授权快照的替身：没有免鉴权模式（dev 模式已删），谁都能用、操作码全有
_ANYONE = {
    "can_access": True,
    "permissions": ["kb:create", "chat:use", "agent:create"],
}


def fake_user_center(handler: Any = None) -> Any:
    """用户中心的替身（UserCenterGateway + MockTransport）：授权快照里人都在请求头写的租户里、
    操作码全有；用户名 = 「用户」+ id。数据权限另用 FakeDataPermissions。

    测权限的用例传自己的 handler，再赋给 rt.user_center_gateway。
    """
    import httpx
    from atlas_knowledge.access.usercenter import UserCenterGateway

    def anyone(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/authz"):
            user = {"status": "active", "tenant_id": req.headers.get("x-tenant-id")}
            return httpx.Response(200, json={**_ANYONE, "user": user})
        assert req.url.path == "/open/v1/users/batch", req.url.path
        ids = json.loads(req.content)["ids"]
        return httpx.Response(200, json=[{"id": uid, "name": f"用户{uid}"} for uid in ids])

    return UserCenterGateway("http://uc", transport=httpx.MockTransport(handler or anyone))


@pytest.fixture
async def rt() -> AsyncIterator[Any]:
    from atlas_knowledge.index.vdb import VectorFactory
    from atlas_knowledge.models.embedding import ModelHub
    from atlas_knowledge.runtime import Runtime
    from atlas_redis import RedisConfig, RedisRuntime
    from qdrant_client import AsyncQdrantClient

    async with get_sessionmaker()() as session:
        await session.execute(text(f"TRUNCATE {', '.join(_TABLES)}"))
        await session.commit()

    # 和生产一样经公共库的客户端：它没有的命令，测试里也用不了
    redis_runtime = RedisRuntime(RedisConfig(url=TEST_REDIS, service="knowledge"))
    redis = redis_runtime.commands
    async for key in redis.scan_iter("kb:*"):
        await redis.delete(key)

    registry = ModelHub()
    registry.register_embedding(FakeEmbedding())
    registry.register_reranker(FakeReranker())
    storage = MemoryStorage()
    runtime = Runtime(
        settings=get_settings(),
        registry=registry,
        vectors=VectorFactory(AsyncQdrantClient(location=":memory:")),
        redis=redis,
        redis_runtime=redis_runtime,
        dispatcher=RecordingQueue(),
        storage_factory=lambda: storage,
        user_center_gateway=fake_user_center(),
        data_permissions=FakeDataPermissions(),
    )
    try:
        yield runtime
    finally:
        await runtime.aclose()
        # 引擎绑定 event loop；每个测试一个 loop，所以每个测试结束都要重建（同运行时 conftest）
        await get_engine().dispose()
        get_engine.cache_clear()
        get_sessionmaker.cache_clear()


@pytest.fixture
async def client(rt: Any) -> AsyncIterator[Any]:
    import httpx
    from atlas_knowledge.api.app import create_app

    app = create_app(runtime=rt)
    app.state.runtime = rt
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://kb", headers={"X-Tenant-Id": TEST_TENANT}
    ) as c:
        yield c


async def run_rebuilds(rt: Any) -> None:
    """把投递器记下的索引版本重建跑一遍。"""
    from atlas_knowledge.index.rebuild import Rebuilder

    queued, rt.dispatcher.rebuilds = list(rt.dispatcher.rebuilds), []
    for version_uuid in queued:
        await Rebuilder(rt, get_sessionmaker()).run_queued(version_uuid)


async def run_indexing(rt: Any) -> None:
    """把投递器记下的文档跑一遍（worker 跑的就是这段：按文档行进入它的租户）。"""
    from atlas_knowledge.document.runner import IngestionPipeline

    queued, rt.dispatcher.queued = list(rt.dispatcher.queued), []
    for doc_uuid in queued:
        await IngestionPipeline(rt, get_sessionmaker()).run_queued(doc_uuid)


def ops_request(method: str, path: str, body: object = None) -> dict[str, Any]:
    """运营中心的签名请求：→ httpx 的 request 参数（content、headers）。"""
    import json
    from uuid import uuid4

    from atlas_opsapi import OperatorStamp, sign

    raw = b"" if body is None else json.dumps(body).encode()
    stamp = OperatorStamp(operator_name="值班", idempotency_key=uuid4())
    headers = sign(OPS_KEY.encode(), method, path, raw, stamp=stamp)
    if body is not None:
        headers["Content-Type"] = "application/json"
    return {"content": raw, "headers": headers}
