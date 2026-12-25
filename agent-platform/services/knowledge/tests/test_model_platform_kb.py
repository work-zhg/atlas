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
    with pytest.raises(PlatformUnavailable, match="missing"):
        await chat.complete([{"role": "user", "content": "x"}])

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
    settings = KnowledgeSettings(chat_client="Service:knowledge-chat")
    chats = PlatformChats("http://gateway", keys, settings)
    assert chats.enrich() is None and chats.query() is None

    settings.enrich_model = "chat-a"
    enrich, query = chats.enrich(), chats.query()
    assert enrich is not None and enrich.model == "chat-a"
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
    with pytest.raises(PlatformUnavailable):
        keys.get(EMBEDDING)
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
    assert [m["provider"] for m in meta["rerank_models"]] == ["fastembed"]


class PlatformEmbedding:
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
        assert await _embedding_of(client, "默认", {}) == ("openai_compatible", "emb-remote")
        picked = await _embedding_of(client, "指定", {"embedding_model": "fake-embedding"})
        assert picked == ("fastembed", "fake-embedding")
    finally:
        async with get_sessionmaker()() as s:
            key = config_table.c.key == DEFAULT_EMBEDDING_MODEL.name
            ids = select(config_table.c.config_uuid).where(key)
            await s.execute(delete(revision_table).where(revision_table.c.config_uuid.in_(ids)))
            await s.execute(delete(config_table).where(key))
            await s.commit()
