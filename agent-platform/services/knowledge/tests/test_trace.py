from __future__ import annotations

from typing import Any

import pytest
from conftest import stored_similarity
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from test_api import ALICE, CUSTOM, _dataset, _upload

TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
PARENT_SPAN = "00f067aa0ba902b7"


@pytest.fixture
def spans(monkeypatch: pytest.MonkeyPatch) -> InMemorySpanExporter:
    import atlas_knowledge.document.runner as runner
    import atlas_knowledge.retrieval.recorder as recorder
    import atlas_knowledge.retrieval.service as service
    import atlas_knowledge.telemetry as telemetry

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    for mod in (telemetry, recorder, service, runner):
        monkeypatch.setattr(mod, "tracer", lambda: provider.get_tracer("test"))
    monkeypatch.setattr(telemetry, "_capture", "io")
    return exporter


async def _hit_raw(client: Any, ds_id: str, query: str, **cfg: Any) -> dict[str, Any]:
    r = await client.post(
        f"/v1/datasets/{ds_id}/hit-testing",
        json={"query": query, "retrieval_config": cfg},
        headers=ALICE,
    )
    assert r.status_code == 200, r.text
    return r.json()


async def test_funnel_truncated_and_threshold(client: Any, rt: Any) -> None:
    ds = await _dataset(client)
    await _upload(client, rt, ds["id"], process_rule=CUSTOM)

    res = await _hit_raw(client, ds["id"], "怎么申请退款", search_method="hybrid_search", top_k=2)
    assert res["retrieval_id"]
    r = await client.get(f"/v1/retrievals/{res['retrieval_id']}", headers=ALICE)
    assert r.status_code == 200, r.text
    f = r.json()
    names = [s["name"] for s in f["stages"]]
    assert names == ["semantic", "full_text", "merged", "rerank", "assemble", "final"], names
    assert f["stages"][0]["dataset_uuid"] == ds["id"] and f["stages"][-1]["dataset_uuid"] is None
    top = f["rows"][0]
    assert top["status"] == "selected" and top["final_rank"] == 1
    assert top["content"].startswith("退款政策") and top["document_name"] == "faq.txt"
    assert [x["final_rank"] for x in f["rows"][:2]] == [1, 2]
    others = f["rows"][2:]
    assert all(o["status"] == "truncated" for o in others), others
    assert all(o["dropped_at"] == names.index("final") for o in others)
    assert len(top["cells"]) == len(names)
    assert all(o["cells"][-1] is None for o in others)

    full = await _hit_raw(client, ds["id"], "怎么申请退款", search_method="hybrid_search")
    s1, s2 = full["records"][0]["score"], full["records"][1]["score"]
    res = await _hit_raw(
        client,
        ds["id"],
        "怎么申请退款",
        search_method="hybrid_search",
        score_threshold_enabled=True,
        score_threshold=(s1 + s2) / 2,
    )
    f = (await client.get(f"/v1/retrievals/{res['retrieval_id']}", headers=ALICE)).json()
    assert "threshold" in [s["name"] for s in f["stages"]]
    assert f["rows"][0]["status"] == "selected"
    assert {o["status"] for o in f["rows"][1:]} == {"below_threshold"}

    q = (await client.get(f"/v1/datasets/{ds['id']}/queries", headers=ALICE)).json()["data"]
    assert q[0]["retrieval_id"] == res["retrieval_id"]
    from uuid import UUID

    from atlas_knowledge.access.auth import Principal
    from atlas_knowledge.db.session import get_sessionmaker
    from atlas_knowledge.errors import NotFound
    from atlas_knowledge.retrieval.service import KnowledgeRetrieval

    bob = Principal(uid="bob", operations=frozenset())
    async with get_sessionmaker()() as s:
        with pytest.raises(NotFound):
            await KnowledgeRetrieval(s, rt).get(bob, UUID(res["retrieval_id"]))


SEMANTIC = {"search_method": "semantic_search"}


async def test_multi_dataset_stages(client: Any, rt: Any) -> None:
    a = await _dataset(client, name="A", retrieval_config=SEMANTIC)
    b = await _dataset(client, name="B", retrieval_config=SEMANTIC)
    await _upload(
        client,
        rt,
        a["id"],
        text="退款政策：七天内可以退款。\n\n发票自动开具。",
        process_rule=CUSTOM,
    )
    await _upload(
        client, rt, b["id"], text="请假需要提前一天申请。\n\n报销每周三处理。", process_rule=CUSTOM
    )
    r = await client.post(
        "/v1/retrieve",
        json={
            "dataset_ids": [a["id"], b["id"]],
            "query": "请假",
            "source_ref": "thread-1",
            "retrieval_config": {"top_k": 1},
        },
        headers=ALICE,
    )
    rid = r.json()["retrieval_id"]
    f = (await client.get(f"/v1/retrievals/{rid}", headers=ALICE)).json()
    per_ds = [(s["name"], s["dataset_name"]) for s in f["stages"] if s["dataset_uuid"]]
    assert per_ds == [("semantic", "A"), ("semantic", "B")]
    assert [s["name"] for s in f["stages"] if not s["dataset_uuid"]] == [
        "merged",
        "assemble",
        "final",
    ]
    assert f["rows"][0]["dataset_name"] == "B" and f["rows"][0]["status"] == "selected"
    assert [(x["dataset_name"], x["status"]) for x in f["rows"][1:]] == [("A", "truncated")]


async def test_lexical_libraries_are_rescored_together(client: Any, rt: Any) -> None:
    a = await _dataset(client, name="A")
    b = await _dataset(client, name="B", retrieval_config={"search_method": "full_text_search"})
    await _upload(
        client,
        rt,
        a["id"],
        text="退款政策：七天内可以退款。\n\n发票自动开具。",
        process_rule=CUSTOM,
    )
    await _upload(
        client, rt, b["id"], text="请假需要提前一天申请。\n\n报销每周三处理。", process_rule=CUSTOM
    )
    r = await client.post(
        "/v1/retrieve",
        json={"dataset_ids": [a["id"], b["id"]], "query": "请假要提前多久申请"},
        headers=ALICE,
    )
    assert r.status_code == 200, r.text
    assert r.json()["records"][0]["content"].startswith("请假需要提前一天申请")
    f = (await client.get(f"/v1/retrievals/{r.json()['retrieval_id']}", headers=ALICE)).json()
    cross = [s["name"] for s in f["stages"] if not s["dataset_uuid"]]
    assert cross == ["merged", "rerank", "assemble", "final"], cross


async def _two_libraries(
    client: Any, rt: Any, cfg_a: dict[str, Any], cfg_b: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    a = await _dataset(client, name="A", retrieval_config=cfg_a)
    b = await _dataset(client, name="B", retrieval_config=cfg_b)
    await _upload(
        client,
        rt,
        a["id"],
        text="退款政策：七天内可以退款。\n\n发票自动开具。",
        process_rule=CUSTOM,
    )
    await _upload(
        client, rt, b["id"], text="请假需要提前一天申请。\n\n报销每周三处理。", process_rule=CUSTOM
    )
    r = await client.post(
        "/v1/retrieve",
        json={
            "dataset_ids": [a["id"], b["id"]],
            "query": "请假要提前多久申请",
            "retrieval_config": {"top_k": 4},
        },
        headers=ALICE,
    )
    assert r.status_code == 200, r.text
    f = await client.get(f"/v1/retrievals/{r.json()['retrieval_id']}", headers=ALICE)
    return r.json()["records"], f.json()


_MODEL_RERANK = {
    "reranking_enable": True,
    "reranking_mode": "reranking_model",
    "reranking_model": {"provider": "fastembed", "model": "fake-reranker"},
}


_WEIGHTED = {"reranking_enable": True, "reranking_mode": "weighted_score"}


async def _asked(rt: Any, monkeypatch: pytest.MonkeyPatch, call: Any) -> tuple[Any, list[Any]]:
    asked: list[Any] = []
    real = rt.vectors._search

    async def spy(collection: str, searches: list[dict[str, Any]]) -> Any:
        asked.extend((s["using"], s["with_vector"]) for s in searches)
        return await real(collection, searches)

    monkeypatch.setattr(rt.vectors, "_search", spy)
    out = await call()
    monkeypatch.undo()
    return out, asked


@pytest.mark.parametrize("own", [SEMANTIC, {"search_method": "hybrid_search", **_WEIGHTED}])
async def test_weighted_scores_come_from_the_search_itself(
    client: Any, rt: Any, monkeypatch: pytest.MonkeyPatch, own: dict[str, Any]
) -> None:
    query, ids = "请假要提前多久申请", []
    for name, text in (("A", "退款政策：七天内可以退款。"), ("B", "请假需要提前一天申请。")):
        ds = await _dataset(client, name=name, retrieval_config=own)
        await _upload(client, rt, ds["id"], text=text, process_rule=CUSTOM)
        ids.append(ds["id"])
    weights = {"vector_setting": {"vector_weight": 1.0}, "keyword_setting": {"keyword_weight": 0.0}}

    async def search(**more: Any) -> dict[str, float]:
        cfg = {"top_k": 4, **_WEIGHTED, "weights": weights, **more}
        body = {"dataset_ids": ids, "query": query, "retrieval_config": cfg}
        r = await client.post("/v1/retrieve", json=body, headers=ALICE)
        assert r.status_code == 200, r.text
        return {rec["segment_uuid"]: rec["score"] for rec in r.json()["records"]}

    want = await stored_similarity(rt, ids, query)
    assert len(want) == 2
    got, asked = await _asked(rt, monkeypatch, search)
    assert got == want
    assert {v for using, v in asked if using == "dense"} == {False}, "得分就是相似度，不用取向量"
    got, asked = await _asked(rt, monkeypatch, lambda: search(mmr_enable=True))
    assert got == want and all(v == ["dense"] for _, v in asked), "按多样性挑选要比较两两的向量"


async def test_same_rerank_model_scores_are_merged_as_is(client: Any, rt: Any) -> None:
    hybrid = {"search_method": "hybrid_search", **_MODEL_RERANK}
    records, f = await _two_libraries(client, rt, hybrid, hybrid)
    assert records[0]["content"].startswith("请假需要提前一天申请")
    q = set("请假要提前多久申请")
    assert records[0]["score"] == pytest.approx(len(q & set(records[0]["content"])) / len(q))
    per_lib = [s for s in f["stages"] if s["dataset_uuid"] and s["name"] == "rerank"]
    assert len(per_lib) == 2
    merged = next(s for s in f["stages"] if s["name"] == "merged" and not s["dataset_uuid"])
    assert merged["attrs"].get("method") is None
    cross = [s["name"] for s in f["stages"] if not s["dataset_uuid"]]
    assert cross == ["merged", "assemble", "final"], cross


async def test_mixed_rerankers_are_merged_by_rank(client: Any, rt: Any) -> None:
    _, f = await _two_libraries(
        client,
        rt,
        {"search_method": "semantic_search", **_MODEL_RERANK},
        {"search_method": "hybrid_search"},
    )
    merged = next(s for s in f["stages"] if s["name"] == "merged" and not s["dataset_uuid"])
    assert merged["attrs"].get("method") == "rrf"
    cross = [s["name"] for s in f["stages"] if not s["dataset_uuid"]]
    assert cross == ["merged", "assemble", "final"], cross


async def test_funnel_stores_one_item_per_segment(client: Any, rt: Any) -> None:
    from atlas_knowledge.db.models import Retrieval
    from atlas_knowledge.db.session import get_sessionmaker
    from sqlalchemy import select

    ds = await _dataset(client, doc_form="hierarchical_model")
    line = "退款政策：七天内可以退款，" + "退款时要提供订单号和付款凭证，" * 6
    await _upload(client, rt, ds["id"], text="\n".join([line] * 4) + "\n\n发票自动开具。")
    res = await _hit_raw(client, ds["id"], "怎么退款", search_method="semantic_search")
    rid = res["retrieval_id"]
    async with get_sessionmaker()() as s:
        row = await s.scalar(select(Retrieval).where(Retrieval.uuid == rid))
        stages = row.stages
    semantic = next(st for st in stages if st["name"] == "semantic")
    assert semantic["count"] >= len(semantic["items"]) > 0
    assert all(set(it) == {"segment", "rank", "score", "points"} for it in semantic["items"])
    assert any(it["points"] > 1 for it in semantic["items"])
    new = (await client.get(f"/v1/retrievals/{rid}", headers=ALICE)).json()

    old = []
    for st in stages:
        items = []
        for it in st["items"]:
            items += [
                {"point": None, "segment": it["segment"], "kind": "child", "score": it["score"]}
            ]
            items += [
                {"point": None, "segment": it["segment"], "kind": "child", "score": it["score"]}
                for _ in range(it["points"] - 1)
            ]
        old.append({k: v for k, v in {**st, "items": items}.items() if k != "count"})
    async with get_sessionmaker()() as s:
        row = await s.scalar(select(Retrieval).where(Retrieval.uuid == rid))
        row.stages = old
        await s.commit()
    legacy = (await client.get(f"/v1/retrievals/{rid}", headers=ALICE)).json()
    assert [(x["segment_uuid"], x["status"]) for x in legacy["rows"]] == [
        (x["segment_uuid"], x["status"]) for x in new["rows"]
    ]
    assert [c and c["points"] for c in legacy["rows"][0]["cells"]] == [
        c and c["points"] for c in new["rows"][0]["cells"]
    ]


async def test_retrieval_log_retention(client: Any, rt: Any) -> None:
    from datetime import timedelta

    from atlas_base import utcnow
    from atlas_knowledge.db.models import QueryLog, Retrieval
    from atlas_knowledge.db.session import get_sessionmaker
    from atlas_knowledge.retrieval.retention import cleanup
    from atlas_tenancy import SystemReason, TenantScope
    from sqlalchemy import func, select, update

    ds = await _dataset(client)
    await _upload(client, rt, ds["id"], process_rule=CUSTOM)
    for q in ("怎么申请退款", "发票怎么开"):
        await _hit_raw(client, ds["id"], q)
    sessions = get_sessionmaker()
    async with sessions() as s:
        with TenantScope.system(SystemReason.SWEEP):
            first = await s.scalar(select(func.min(Retrieval.id)))
            old = utcnow() - timedelta(days=40)
            await s.execute(update(Retrieval).where(Retrieval.id == first).values(created_at=old))
            await s.execute(
                update(QueryLog)
                .where(QueryLog.id == select(func.min(QueryLog.id)).scalar_subquery())
                .values(created_at=old)
            )
        await s.commit()
    with TenantScope.isolated():
        assert await cleanup(sessions, 0) == 0, "0 = 一直保留"
        assert await cleanup(sessions, 30) == 2
    async with sessions() as s:
        with TenantScope.system(SystemReason.SWEEP):
            assert await s.scalar(select(func.count()).select_from(Retrieval)) == 1
            assert await s.scalar(select(func.count()).select_from(QueryLog)) == 1


async def test_trace_propagation_and_content(
    client: Any, rt: Any, spans: InMemorySpanExporter, monkeypatch: pytest.MonkeyPatch
) -> None:
    ds = await _dataset(client)
    await _upload(client, rt, ds["id"], process_rule=CUSTOM)
    ingest = {s.name for s in spans.get_finished_spans()}
    assert {"knowledge.ingest", "knowledge.ingest.parse", "knowledge.ingest.load"} <= ingest
    spans.clear()

    monkeypatch.setattr(rt.settings, "trace_url_template", "http://jaeger/trace/{trace_id}")
    r = await client.post(
        f"/v1/datasets/{ds['id']}/hit-testing",
        json={"query": "怎么申请退款", "retrieval_config": {"search_method": "hybrid_search"}},
        headers={**ALICE, "traceparent": f"00-{TRACE_ID}-{PARENT_SPAN}-01"},
    )
    assert r.json()["trace_id"] == TRACE_ID

    got = {s.name: s for s in spans.get_finished_spans()}
    assert all(format(s.context.trace_id, "032x") == TRACE_ID for s in got.values())
    server = got[f"POST /v1/datasets/{ds['id']}/hit-testing"]
    assert format(server.parent.span_id, "016x") == PARENT_SPAN
    root = got["knowledge.retrieve"]
    assert root.parent.span_id == server.context.span_id
    for name in ("knowledge.semantic", "knowledge.full_text", "knowledge.rerank"):
        assert got[name].parent.span_id == root.context.span_id, name
    assert got["knowledge.embed_query"].attributes["openinference.span.kind"] == "EMBEDDING"
    assert got["knowledge.rerank"].attributes["knowledge.candidates"] >= 1

    assert root.attributes["langfuse.observation.input"] == "怎么申请退款"
    assert "退款政策" in root.attributes["langfuse.observation.output"]
    assert "langfuse.observation.output" not in got["knowledge.rerank"].attributes

    f = (await client.get(f"/v1/retrievals/{r.json()['retrieval_id']}", headers=ALICE)).json()
    assert f["trace_id"] == TRACE_ID and f["trace_url"] == f"http://jaeger/trace/{TRACE_ID}"
