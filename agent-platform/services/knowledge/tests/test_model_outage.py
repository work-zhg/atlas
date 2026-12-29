from __future__ import annotations

from typing import Any

import httpx
import pytest
from atlas_knowledge.errors import ModelUnavailable
from atlas_knowledge.i18n import t
from atlas_knowledge.models import remote_models
from atlas_knowledge.models.llm import Breaker
from atlas_knowledge.models.remote_models import RemoteEmbedding, RemoteReranker
from conftest import FakeEmbedding
from test_api import ALICE, CUSTOM, _dataset, _upload


class Upstream:
    def __init__(self) -> None:
        self.status: int | None = None
        self.calls = 0

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        if self.status is not None:
            return httpx.Response(self.status, json={"error": "down"})
        if request.url.path.endswith("/rerank"):
            return httpx.Response(200, json={"results": [{"index": 0, "relevance_score": 0.9}]})
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1, 0.2]}]})


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(remote_models.time, "sleep", lambda _s: None)


def _embedding(up: Upstream, breaker: Breaker) -> RemoteEmbedding:
    return RemoteEmbedding(
        "emb",
        base_url="http://gw/v1",
        transport=httpx.MockTransport(up.handle),
        breaker=breaker,
    )


def test_query_retries_less_than_ingestion() -> None:
    up = Upstream()
    emb = _embedding(up, Breaker(threshold=100))
    up.status, up.calls = 502, 0
    with pytest.raises(ModelUnavailable):
        emb.embed_query("问题")
    assert up.calls == 2
    up.calls = 0
    with pytest.raises(ModelUnavailable):
        emb.embed_documents(["一段"])
    assert up.calls == 4


def test_breaker_opens_after_repeated_failures_and_recovers() -> None:
    now = [0.0]
    breaker = Breaker(threshold=3, cooldown_s=60, clock=lambda: now[0])
    up = Upstream()
    emb = _embedding(up, breaker)
    up.status = 503
    for _ in range(3):
        with pytest.raises(ModelUnavailable):
            emb.embed_query("问题")
    up.calls = 0
    with pytest.raises(ModelUnavailable, match="暂时不可用") as err:
        emb.embed_query("问题")
    assert up.calls == 0 and err.value.status_code == 503
    now[0] += 61
    up.status = None
    assert emb.embed_query("问题") == pytest.approx([0.1, 0.2])


def test_client_errors_do_not_trip_the_breaker() -> None:
    breaker = Breaker(threshold=1)
    up = Upstream()
    rr = RemoteReranker(
        "rr",
        provider="cohere_compatible",
        base_url="http://gw/v1",
        transport=httpx.MockTransport(up.handle),
        breaker=breaker,
    )
    up.status = 400
    with pytest.raises(httpx.HTTPStatusError):
        rr.rerank("问题", ["一段"])
    assert not breaker.is_open
    up.status = None
    assert rr.rerank("问题", ["一段"]) == [0.9]


class DownReranker:
    model = "down-reranker"

    def rerank(self, query: str, texts: list[str]) -> list[float]:
        raise ModelUnavailable("重排模型 down-reranker 暂时不可用（HTTP 502）")


class FlakyEmbedding(FakeEmbedding):
    model = "flaky-embedding"
    down = False

    def embed_query(self, text: str) -> list[float]:
        if self.down:
            raise ModelUnavailable(
                t("model.unavailable", model="flaky-embedding", reason="ConnectError")
            )
        return super().embed_query(text)


async def _funnel(client: Any, retrieval_id: str) -> dict[str, Any]:
    return (await client.get(f"/v1/retrievals/{retrieval_id}", headers=ALICE)).json()


async def test_rerank_model_outage_degrades_to_no_rerank(client: Any, rt: Any) -> None:
    rt.registry.register_reranker(DownReranker())
    ds = await _dataset(
        client,
        retrieval_config={
            "search_method": "semantic_search",
            "reranking_enable": True,
            "reranking_mode": "reranking_model",
            "reranking_model": {"provider": "fastembed", "model": "down-reranker"},
        },
    )
    await _upload(
        client, rt, ds["id"], text="请假需要提前一天申请。\n\n报销每周三处理。", process_rule=CUSTOM
    )
    r = await client.post(
        "/v1/retrieve", json={"dataset_ids": [ds["id"]], "query": "请假要提前多久"}, headers=ALICE
    )
    assert r.status_code == 200, r.text
    assert r.json()["records"][0]["content"].startswith("请假")
    stages = (await _funnel(client, r.json()["retrieval_id"]))["stages"]
    rerank = next(s for s in stages if s["name"] == "rerank")
    assert "暂时不可用" in rerank["attrs"]["degraded"]


async def test_libraries_on_a_down_embedding_model_are_skipped(client: Any, rt: Any) -> None:
    flaky = FlakyEmbedding()
    rt.registry.register_embedding(flaky)
    semantic = {"search_method": "semantic_search"}
    ok = await _dataset(client, name="正常", retrieval_config=semantic)
    bad = await _dataset(
        client, name="Colab", embedding_model="flaky-embedding", retrieval_config=semantic
    )
    await _upload(client, rt, ok["id"], text="请假需要提前一天申请。", process_rule=CUSTOM)
    await _upload(client, rt, bad["id"], text="请假流程见 OA 系统。", process_rule=CUSTOM)
    flaky.down = True

    body = {"dataset_ids": [ok["id"], bad["id"]], "query": "请假要提前多久申请"}
    r = await client.post("/v1/retrieve", json=body, headers=ALICE)
    assert r.status_code == 200, r.text
    assert {x["dataset_name"] for x in r.json()["records"]} == {"正常"}
    stages = (await _funnel(client, r.json()["retrieval_id"]))["stages"]
    skipped = [s for s in stages if s["name"] == "unavailable"]
    assert [s["dataset_name"] for s in skipped] == ["Colab"]
    assert skipped[0]["attrs"]["reason"] == "flaky-embedding 暂时不可用（ConnectError）"

    r = await client.post(
        "/v1/retrieve", json={"dataset_ids": [bad["id"]], "query": "请假"}, headers=ALICE
    )
    assert r.status_code == 503
    assert "flaky-embedding" in r.json()["message"]
