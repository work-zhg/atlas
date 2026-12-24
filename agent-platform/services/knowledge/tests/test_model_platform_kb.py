"""知识库经模型管理平台（agent-platform/doc/design/model-design.html 第 9 章）：
各用途按「类型:编码」取服务级客户端 Key，带着它调模型网关；Key 被重置时 401 → 重取再试。
对话走网关的通用入口 /universal/v1/messages（Anthropic 格式），向量走 /v1/embeddings。"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from atlas_appconfig.db import config_table, revision_table
from atlas_knowledge.db.session import get_sessionmaker
from atlas_knowledge.models.embedding import DEFAULT_EMBEDDING_MODEL
from atlas_knowledge.models.model_platform import (
    PlatformChat,
    PlatformChats,
    PlatformKeyAuth,
    PlatformUnavailable,
    ServiceKeys,
    parse_client,
)
from atlas_knowledge.models.remote_models import RemoteEmbedding
from atlas_knowledge.settings import KnowledgeSettings
from conftest import TEST_TENANT, ops_request
from sqlalchemy import delete, select

CHAT = ("Service", "knowledge-chat")
EMBEDDING = ("Service", "knowledge-embedding")


class FakePlatform:
    """平台的接口 GET /api/v1/keys/clients/{类型}/{编码}/credential → 状态、原文、可用模型。"""

    def __init__(self) -> None:
        self.keys: dict[tuple[str, str], dict[str, Any]] = {}
        self.fetches = 0
        self.down = False

    def assign(
        self,
        client: tuple[str, str],
        models: list[str],
        secret: str,
        thinking: dict[str, str] | None = None,
    ) -> None:
        self.keys[client] = {
            "status": "active",
            "key": secret,
            "models": [
                {"name": m, "capabilities": {"thinking": (thinking or {}).get(m, "none")}}
                for m in models
            ],
        }

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.fetches += 1
        assert request.headers["x-caller-app"] == "atlas"
        # 服务 Key 是租户自己的：按当前租户取（conftest 让每个用例都在 TEST_TENANT 里）
        assert request.headers["x-tenant-id"] == TEST_TENANT
        if self.down:
            return httpx.Response(503)
        kind, code, last = request.url.path.removeprefix("/api/v1/keys/clients/").split("/")
        assert last == "credential"
        slot = (kind, code)
        if slot not in self.keys:
            return httpx.Response(404, json={"code": "NOT_FOUND", "message": "not found"})
        return httpx.Response(200, json=self.keys[slot])


class FakeLiteLLM:
    """模型网关：只认 valid 里的 Key，别的回 401。对话只有通用入口（Anthropic 格式），
    回一个思考块 + 一个正文块（会思考的模型就是这样）。"""

    def __init__(self, *valid: str) -> None:
        self.valid = set(valid)
        self.seen: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if token not in self.valid:
            return httpx.Response(401, json={"error": {"type": "token_not_found_in_db"}})
        body = json.loads(request.content)
        if request.url.path == "/v1/embeddings":
            data = [{"index": i, "embedding": [0.1, 0.2]} for i in range(len(body["input"]))]
            return httpx.Response(200, json={"data": data, "usage": {"total_tokens": 3}})
        if request.url.path != "/universal/v1/messages":
            # 同格式入口：模型没有 OpenAI 线路时网关就是这样回的
            return httpx.Response(400, json={"error": {"code": "format_unsupported"}})
        content = [{"type": "thinking", "thinking": "先想想"}, {"type": "text", "text": "好"}]
        return httpx.Response(200, json={"content": content, "stop_reason": "end_turn"})


@pytest.fixture
def platform() -> FakePlatform:
    return FakePlatform()


@pytest.fixture
def keys(platform: FakePlatform) -> ServiceKeys:
    return ServiceKeys(
        "http://platform",
        app_code="atlas",
        ttl_s=60,
        transport=httpx.MockTransport(platform.handle),
    )


def test_parse_client() -> None:
    assert parse_client("Service:knowledge-chat") == CHAT
    assert parse_client(None) is None and parse_client("") is None
    with pytest.raises(ValueError):
        parse_client("knowledge-chat")


@pytest.mark.asyncio
async def test_chat_calls_litellm_with_the_service_key(
    platform: FakePlatform, keys: ServiceKeys
) -> None:
    litellm = FakeLiteLLM("sk-chat")
    chat = PlatformChat(
        "http://litellm:4000", keys, CHAT, "chat-a", transport=httpx.MockTransport(litellm.handle)
    )
    # 平台上还没有这把 Key：抛出，调用方按「LLM 不可用」降级
    with pytest.raises(PlatformUnavailable, match="missing"):
        await chat.complete([{"role": "user", "content": "x"}])

    # 不可用的结果也短缓存：管理员配好之后最多滞后 ttl
    platform.assign(CHAT, ["chat-b"], "sk-chat")
    keys.get(CHAT, fresh=True)
    with pytest.raises(PlatformUnavailable, match="没有分配模型 chat-a"):
        await chat.complete([{"role": "user", "content": "x"}])

    platform.assign(CHAT, ["chat-a"], "sk-chat")
    keys.get(CHAT, fresh=True)
    assert await chat.complete([{"role": "user", "content": "x"}]) == "好"
    call = litellm.seen[-1]
    assert str(call.url) == "http://litellm:4000/universal/v1/messages"
    assert call.headers["authorization"] == "Bearer sk-chat"
    assert json.loads(call.content)["model"] == "chat-a"
    await chat.aclose()


@pytest.mark.asyncio
async def test_chat_uses_the_universal_entry_and_respects_thinking(
    platform: FakePlatform, keys: ServiceKeys
) -> None:
    """只有 Anthropic 线路的模型也能用：按 Anthropic 格式发，系统提示词放 system，正文只取 text 块。
    思考能关的关掉；关不掉的（always_on）max_tokens 加上思考预算，否则正文被挤没。"""
    gateway = FakeLiteLLM("sk-chat")
    thinking = {"opt": "optional", "always": "always_on", "plain": "none"}
    platform.assign(CHAT, list(thinking), "sk-chat", thinking)
    msgs = [{"role": "system", "content": "只回 JSON"}, {"role": "user", "content": "挑库"}]
    sent = {}
    for model in thinking:
        chat = PlatformChat(
            "http://gw",
            keys,
            CHAT,
            model,
            thinking_tokens=4096,
            transport=httpx.MockTransport(gateway.handle),
        )
        assert await chat.complete(msgs, max_tokens=300, json_mode=True) == "好"
        sent[model] = json.loads(gateway.seen[-1].content)
        await chat.aclose()

    assert sent["opt"]["system"] == "只回 JSON"
    assert sent["opt"]["messages"] == [{"role": "user", "content": "挑库"}]
    assert sent["opt"]["thinking"] == {"type": "disabled"} and sent["opt"]["max_tokens"] == 300
    assert "thinking" not in sent["always"] and sent["always"]["max_tokens"] == 300 + 4096
    assert "thinking" not in sent["plain"] and sent["plain"]["max_tokens"] == 300


@pytest.mark.asyncio
async def test_chat_models_follow_the_system_params(keys: ServiceKeys) -> None:
    """入库增强、查询理解的模型是系统参数：运营中心改了（LiveParams 改设置），下一次取就是新的。"""
    settings = KnowledgeSettings(chat_client="Service:knowledge-chat")
    chats = PlatformChats("http://gateway", keys, settings)
    # 没配模型：不做增强、不做查询理解
    assert chats.enrich() is None and chats.query() is None

    settings.enrich_model = "chat-a"
    enrich, query = chats.enrich(), chats.query()
    assert enrich is not None and enrich.model == "chat-a"
    # 查询理解没单独配模型：同入库增强，但不重试、超时短，是另一个客户端
    assert query is not None and query.model == "chat-a" and query is not enrich

    settings.query_model = "chat-b"
    query_b = chats.query()
    assert query_b is not None and query_b.model == "chat-b"
    assert chats.enrich() is enrich
    await chats.aclose()


@pytest.mark.asyncio
async def test_chat_refetches_the_key_after_a_reset(
    platform: FakePlatform, keys: ServiceKeys
) -> None:
    platform.assign(CHAT, ["chat-a"], "sk-old")
    litellm = FakeLiteLLM("sk-old")
    chat = PlatformChat(
        "http://litellm:4000", keys, CHAT, "chat-a", transport=httpx.MockTransport(litellm.handle)
    )
    assert await chat.complete([{"role": "user", "content": "x"}]) == "好"

    # 管理员重置了 Key：缓存里还是旧的，LiteLLM 回 401 → 重取一次再试
    platform.assign(CHAT, ["chat-a"], "sk-new")
    litellm.valid = {"sk-new"}
    assert await chat.complete([{"role": "user", "content": "x"}]) == "好"
    assert [r.headers["authorization"] for r in litellm.seen[-2:]] == [
        "Bearer sk-old",
        "Bearer sk-new",
    ]
    await chat.aclose()


def test_remote_embedding_uses_the_service_key_and_survives_a_reset(
    platform: FakePlatform, keys: ServiceKeys
) -> None:
    platform.assign(EMBEDDING, ["emb-a"], "sk-old")
    litellm = FakeLiteLLM("sk-old")
    emb = RemoteEmbedding(
        "emb-a",
        base_url="http://litellm:4000/v1",
        transport=httpx.MockTransport(litellm.handle),
        auth=PlatformKeyAuth(keys, EMBEDDING),
    )
    assert emb.dim == 2
    assert litellm.seen[-1].url.path == "/v1/embeddings"
    assert litellm.seen[-1].headers["authorization"] == "Bearer sk-old"

    platform.assign(EMBEDDING, ["emb-a"], "sk-new")
    litellm.valid = {"sk-new"}
    assert emb.embed_documents(["一段文字"])[0] == pytest.approx([0.1, 0.2])
    assert litellm.seen[-1].headers["authorization"] == "Bearer sk-new"


def test_platform_outage_keeps_the_last_key(platform: FakePlatform, keys: ServiceKeys) -> None:
    platform.assign(CHAT, ["chat-a"], "sk-chat")
    assert keys.get(CHAT).key == "sk-chat"
    platform.down = True
    assert keys.get(CHAT, fresh=True).key == "sk-chat"
    # 从没取到过的：平台不可用就是不可用
    with pytest.raises(PlatformUnavailable):
        keys.get(EMBEDDING)
    # 短缓存：缓存期内不再请求平台
    platform.down = False
    before = platform.fetches
    keys.get(CHAT)
    assert platform.fetches == before


@pytest.mark.asyncio
async def test_meta_lists_the_models_of_the_service_keys(
    rt: Any, client: Any, platform: FakePlatform, keys: ServiceKeys
) -> None:
    rt.service_keys = keys
    rt.settings = rt.settings.model_copy(
        update={
            "embedding_client": "Service:knowledge-embedding",
            "rerank_client": "Service:knowledge-rerank",
        }
    )
    platform.assign(EMBEDDING, ["emb-a", "emb-b"], "sk-emb")
    meta = (await client.get("/v1/meta", headers={"X-Uid": "alice"})).json()
    remote = [m["model"] for m in meta["embedding_models"] if m["provider"] == "openai_compatible"]
    assert remote == ["emb-a", "emb-b"]
    # 重排的 Key 平台上还没有：只列本地模型
    assert [m["provider"] for m in meta["rerank_models"]] == ["fastembed"]


class PlatformEmbedding:
    """模型平台上的向量模型（只看建库选了谁）。"""

    provider = "openai_compatible"
    model = "emb-remote"
    dim = 8

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[1.0] * self.dim for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return [1.0] * self.dim


async def _embedding_of(client: Any, name: str, body: dict[str, Any]) -> tuple[str, str]:
    alice = {"X-Uid": "alice"}
    r = await client.post("/v1/datasets", json={"name": name, **body}, headers=alice)
    assert r.status_code == 201, r.text
    path = f"/v1/datasets/{r.json()['id']}/index-versions"
    v = (await client.get(path, headers=alice)).json()["data"][0]
    return v["embedding_provider"], v["embedding_model"]


@pytest.mark.asyncio
async def test_new_datasets_default_to_the_system_param_model(rt: Any, client: Any) -> None:
    rt.registry.register_embedding(PlatformEmbedding())
    await client._transport.app.state.capacity.config.register()
    path = f"/ops/v1/configs/{DEFAULT_EMBEDDING_MODEL.name}"
    try:
        version = (await client.request("GET", path, **ops_request("GET", path))).json()["version"]
        body = {"value": "emb-remote", "expected_version": version}
        r = await client.put(path, **ops_request("PUT", path, body))
        assert r.status_code == 200, r.text
        # 没指定模型：用系统参数定的模型平台上的模型
        assert await _embedding_of(client, "默认", {}) == ("openai_compatible", "emb-remote")
        # 指定了的照旧
        picked = await _embedding_of(client, "指定", {"embedding_model": "fake-embedding"})
        assert picked == ("fastembed", "fake-embedding")
    finally:
        async with get_sessionmaker()() as s:
            key = config_table.c.key == DEFAULT_EMBEDDING_MODEL.name
            ids = select(config_table.c.config_uuid).where(key)
            await s.execute(delete(revision_table).where(revision_table.c.config_uuid.in_(ids)))
            await s.execute(delete(config_table).where(key))
            await s.commit()
