"""检索（doc/knowledge-enterprise-design.html §7）：查询理解、元数据过滤、文档级权限、
版本与时效、RRF、结果多样性、漏斗。"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from atlas_knowledge.dataset.fields import BUILTIN_FIELDS, FieldDef
from atlas_knowledge.errors import Invalid
from atlas_knowledge.retrieval.filters import RetrievalScope
from atlas_knowledge.retrieval.ranking import Ranking
from conftest import run_indexing

ALICE = {"X-Uid": "alice"}
CUSTOM = {
    "mode": "custom",
    "rules": {"segmentation": {"separator": "\\n\\n", "max_tokens": 200, "chunk_overlap": 0}},
}
SEMANTIC = {"search_method": "semantic_search", "top_k": 5}


class ScriptedChat:
    """查询理解的假 LLM：按脚本回 JSON，记下提示词。"""

    model = "fake-llm"

    def __init__(self, reply: dict[str, Any] | Exception) -> None:
        self.reply = reply
        self.prompts: list[str] = []

    async def complete(self, messages: list[dict[str, str]], **_: Any) -> str:
        self.prompts.append(messages[-1]["content"])
        if isinstance(self.reply, Exception):
            raise self.reply
        return json.dumps(self.reply, ensure_ascii=False)


async def _dataset(client: Any, **body: Any) -> dict[str, Any]:
    r = await client.post(
        "/v1/datasets",
        json={"name": "制度库", "embedding_model": "fake-embedding", **body},
        headers=ALICE,
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _upload(
    client: Any, rt: Any, ds_id: str, text: str, name: str, **form: Any
) -> dict[str, Any]:
    data = {"process_rule": json.dumps(CUSTOM)}
    data.update({k: v if isinstance(v, str) else json.dumps(v) for k, v in form.items()})
    r = await client.post(
        f"/v1/datasets/{ds_id}/documents",
        files=[("files", (name, text.encode(), "text/plain"))],
        data=data,
        headers=ALICE,
    )
    assert r.status_code == 201, r.text
    await run_indexing(rt)
    return r.json()["documents"][0]


async def _hit(client: Any, ds_id: str, query: str, **body: Any) -> dict[str, Any]:
    r = await client.post(
        f"/v1/datasets/{ds_id}/hit-testing",
        json={"query": query, "retrieval_config": body.pop("cfg", SEMANTIC), **body},
        headers=ALICE,
    )
    assert r.status_code == 200, r.text
    return r.json()


def _docs(res: dict[str, Any]) -> set[str]:
    return {r["document_name"] for r in res["records"]}


# ───────────────────────────────────────────── 过滤表达式


def test_filter_validation_and_compile() -> None:
    fields = {**BUILTIN_FIELDS, "year": FieldDef("year", "number")}
    assert RetrievalScope.validate({"field": "year", "op": "gte", "value": "2026"}, fields) == {
        "field": "year",
        "op": "range",
        "value": {"gte": 2026.0},
    }
    for bad in (
        {"field": "nope", "op": "eq", "value": 1},
        {"field": "doc_type", "op": "gt", "value": 1},
        {"field": "year", "op": "like", "value": 1},
        {"or": []},
    ):
        with pytest.raises(Invalid):
            RetrievalScope.validate(bad, fields)
    # 多库：某库没定义的字段在该库视为不限（and 里去掉；or 里整个 or 不限）
    expr = RetrievalScope.validate(
        {"or": [{"field": "year", "op": "eq", "value": 1}, {"field": "doc_type", "value": "pdf"}]},
        fields,
    )
    assert RetrievalScope.compile(expr, dict(BUILTIN_FIELDS)) is None
    assert RetrievalScope.compile(expr, fields) is not None


def test_rrf_writes_the_fused_score_back_onto_hits() -> None:
    """混合检索融合的是 Hit：融合后的分数要写回，不能留着融合前某一路的原始分（余弦或 BM25）。"""
    from atlas_knowledge.index.vdb import Hit

    semantic = [Hit("a", 0.91, {}), Hit("b", 0.80, {})]
    full_text = [Hit("b", 12.5, {}), Hit("a", 3.0, {})]
    out = Ranking.fuse([semantic, full_text], key=lambda h: h.id)
    # 两路各排一次第一、一次第二：融合分相同，而且是 RRF 的量纲（远小于 1），不是 12.5 这样的 BM25
    assert {h.id for h in out} == {"a", "b"}
    assert out[0].score == out[1].score < 1


def test_rrf_rewards_items_ranked_high_in_many_lists() -> None:
    out = Ranking.fuse([["a", "b", "c"], ["b", "c", "a"], ["b", "d"]], key=lambda x: x)
    assert out[0] == "b" and set(out) == {"a", "b", "c", "d"}


# ───────────────────────────────────────────── 库级权限（没有文档级权限）


async def test_only_library_visibility_and_data_permission(client: Any, rt: Any) -> None:
    """公有的库谁都能检索；私有的库只看用户中心数据权限；库里的文档不再分谁能看。"""
    public = await _dataset(client, name="公有库", visibility="public")
    private = await _dataset(client, name="私有库")
    hr = await _upload(client, rt, public["id"], "薪酬调整方案：人力资源部内部。", "hr.txt")
    await _upload(client, rt, public["id"], "差旅报销制度：全员适用。", "trip.txt")
    await _upload(client, rt, private["id"], "销售提成方案：按季度结算。", "sales.txt")
    assert "acl" not in hr

    async def retrieve(auth_uid: str) -> tuple[set[str], list[str]]:
        r = await client.post(
            "/v1/retrieve",
            json={
                "dataset_ids": [public["id"], private["id"]],
                "query": "方案",
                "retrieval_config": SEMANTIC,
            },
            headers={"X-Uid": "zhang", "X-Auth-Uid": auth_uid},
        )
        assert r.status_code == 200, r.text
        return {x["document_name"] for x in r.json()["records"]}, r.json()["skipped"]

    # bob 没有任何数据权限：公有库的全部文档都看得到，私有库跳过
    assert await retrieve("bob") == ({"hr.txt", "trip.txt"}, [private["id"]])
    # 在用户中心给 bob 授私有库的读权限，立即生效
    r = await client.post(
        f"/v1/datasets/{private['id']}/grants",
        json={"level": "READ", "subjects": [{"type": "user", "id": "bob"}]},
        headers=ALICE,
    )
    assert r.status_code == 201, r.text
    assert await retrieve("bob") == ({"hr.txt", "trip.txt", "sales.txt"}, [])


# ───────────────────────────────────────────── 元数据过滤 + 查询理解抽取


async def test_metadata_filter_and_llm_extraction(client: Any, rt: Any) -> None:
    ds = await _dataset(client)
    base = f"/v1/datasets/{ds['id']}"
    r = await client.post(
        f"{base}/metadata-fields",
        json={"name": "year", "type": "number", "description": "制度版本年份", "llm_extract": True},
        headers=ALICE,
    )
    assert r.status_code == 201, r.text
    await client.post(
        f"{base}/metadata-fields",
        json={"name": "region", "type": "enum", "options": ["华东", "华北"]},
        headers=ALICE,
    )
    fields = (await client.get(f"{base}/metadata-fields", headers=ALICE)).json()["data"]
    assert {f["name"] for f in fields} >= {"year", "region", "doc_type", "uploaded_at"}

    await _upload(
        client, rt, ds["id"], "差旅标准：每晚三百元。", "2025.txt", metadata={"year": 2025}
    )
    await _upload(
        client,
        rt,
        ds["id"],
        "差旅标准：每晚五百元。",
        "2026.txt",
        metadata={"year": 2026, "region": "华东"},
    )
    bad = await client.post(
        f"{base}/documents",
        files=[("files", ("x.txt", b"x", "text/plain"))],
        data={"metadata": json.dumps({"region": "西南"})},
        headers=ALICE,
    )
    assert bad.status_code == 400

    flt = {"field": "year", "op": "gte", "value": 2026}
    assert _docs(await _hit(client, ds["id"], "差旅标准", filter=flt)) == {"2026.txt"}
    both = {"and": [flt, {"field": "region", "op": "in", "value": ["华北"]}]}
    assert _docs(await _hit(client, ds["id"], "差旅标准", filter=both)) == set()
    assert _docs(
        await _hit(client, ds["id"], "差旅标准", filter={"field": "doc_type", "value": "txt"})
    )
    r = await client.post(
        f"{base}/hit-testing",
        json={"query": "x", "filter": {"field": "nope", "value": 1}},
        headers=ALICE,
    )
    assert r.status_code == 400

    # 问题里说了「2025 版」：查询理解抽出 year = 2025，只收窄
    rt.llm = ScriptedChat({"filters": [{"field": "year", "op": "eq", "value": 2025}]})
    res = await _hit(client, ds["id"], "2025 版的差旅标准")
    assert _docs(res) == {"2025.txt"}
    assert res["query_plan"]["filters"] == {"field": "year", "op": "eq", "value": 2025.0}
    assert "year（number）" in rt.llm.prompts[0]
    # 抽出没定义 / 不允许抽取的字段：丢掉，不报错
    rt.llm = ScriptedChat({"filters": [{"field": "region", "op": "eq", "value": "华东"}]})
    assert _docs(await _hit(client, ds["id"], "华东 2025 版的差旅标准")) == {"2025.txt", "2026.txt"}


# ───────────────────────────────────────────── 版本与时效


async def test_new_version_supersedes_old(client: Any, rt: Any) -> None:
    ds = await _dataset(client)
    v1 = await _upload(client, rt, ds["id"], "年假：每年五天。", "年假制度-v1.txt")
    before = datetime.now(UTC)
    v2 = await _upload(
        client, rt, ds["id"], "年假：每年十天。", "年假制度-v2.txt", supersedes=v1["id"]
    )
    base = f"/v1/datasets/{ds['id']}/documents"
    old = (await client.get(f"{base}/{v1['id']}", headers=ALICE)).json()
    new = (await client.get(f"{base}/{v2['id']}", headers=ALICE)).json()
    assert old["is_current"] is False and old["valid_to"] is not None
    assert new["is_current"] is True and new["version_group"] == old["version_group"]

    assert _docs(await _hit(client, ds["id"], "年假几天")) == {"年假制度-v2.txt"}
    res = await _hit(client, ds["id"], "年假几天", include_superseded=True)
    assert _docs(res) == {"年假制度-v1.txt", "年假制度-v2.txt"}
    stale = next(r for r in res["records"] if r["document_name"] == "年假制度-v1.txt")
    assert stale["document_version"]["is_current"] is False
    # 按切换之前的时间点检索：只有旧版本
    past = (before - timedelta(seconds=1)).isoformat()
    assert _docs(await _hit(client, ds["id"], "年假几天", as_of=past)) == {"年假制度-v1.txt"}


async def test_resegment_uploads_a_new_version(client: Any, rt: Any) -> None:
    """重新分段：原文件 + 新规则入库新版本，完成后取代旧的；文档名沿用（可能改过名）。"""
    ds = await _dataset(client)
    v1 = await _upload(client, rt, ds["id"], "年假：每年五天。\n病假：每年十天。", "制度.txt")
    base = f"/v1/datasets/{ds['id']}/documents"
    await client.patch(f"{base}/{v1['id']}", json={"name": "假期制度"}, headers=ALICE)
    r = await client.post(
        f"{base}/{v1['id']}/resegment",
        json={"process_rule": {"mode": "automatic"}},
        headers=ALICE,
    )
    assert r.status_code == 201, r.text
    (v2,) = r.json()["documents"]
    assert v2["name"] == "假期制度"
    await run_indexing(rt)
    old = (await client.get(f"{base}/{v1['id']}", headers=ALICE)).json()
    new = (await client.get(f"{base}/{v2['id']}", headers=ALICE)).json()
    assert new["indexing_status"] == "completed" and new["is_current"] is True
    assert old["is_current"] is False and new["version_group"] == old["version_group"]
    # 读不到这个库的人：404
    r = await client.post(f"{base}/{v2['id']}/resegment", json={}, headers={"X-Uid": "bob"})
    assert r.status_code == 404


async def test_validity_window(client: Any, rt: Any) -> None:
    ds = await _dataset(client)
    future = (datetime.now(UTC) + timedelta(days=30)).isoformat()
    expired = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    await _upload(client, rt, ds["id"], "新规：下月起报销线上提交。", "new.txt", valid_from=future)
    await _upload(client, rt, ds["id"], "旧规：报销纸质提交。", "old.txt", valid_to=expired)
    await _upload(client, rt, ds["id"], "通用：报销需发票。", "now.txt")
    assert _docs(await _hit(client, ds["id"], "报销")) == {"now.txt"}
    later = (datetime.now(UTC) + timedelta(days=31)).isoformat()
    assert _docs(await _hit(client, ds["id"], "报销", as_of=later)) == {"new.txt", "now.txt"}


# ───────────────────────────────────────────── 查询理解：改写、多查询、HyDE、分解、降级


async def test_rewrite_with_history_and_multi_query(client: Any, rt: Any) -> None:
    ds = await _dataset(client, retrieval_config={**SEMANTIC, "multi_query": True, "hyde": True})
    await _upload(client, rt, ds["id"], "出差住宿标准：一线城市每晚五百元。", "hotel.txt")
    await _upload(client, rt, ds["id"], "出差餐补：每天一百元。", "meal.txt")
    rt.llm = ScriptedChat(
        {
            "rewrite": "出差住宿标准是多少",
            "queries": ["差旅酒店报销上限", "出差住宿费用标准"],
            "hyde": "一线城市住宿每晚不超过五百元。",
        }
    )
    history = [
        {"role": "user", "content": "出差有哪些补贴？"},
        {"role": "assistant", "content": "有餐补和住宿补贴。"},
    ]
    res = await _hit(client, ds["id"], "那住宿呢", history=history, cfg=None)
    assert res["records"][0]["document_name"] == "hotel.txt"
    plan = res["query_plan"]
    assert plan["rewrite"] == "出差住宿标准是多少" and len(plan["queries"]) == 2
    assert "对话历史" in rt.llm.prompts[0]

    # 漏斗：查询理解 → 各表述召回 → RRF
    funnel = (await client.get(f"/v1/retrievals/{res['retrieval_id']}", headers=ALICE)).json()
    names = [s["name"] for s in funnel["stages"]]
    assert names[0] == "query_understanding"
    assert names.count("semantic") == 4  # 改写 + 2 个表述 + HyDE
    assert "merged" in names

    # 同一问题再来：走缓存，不再调 LLM
    calls = len(rt.llm.prompts)
    await _hit(client, ds["id"], "那住宿呢", history=history, cfg=None)
    assert len(rt.llm.prompts) == calls


async def test_decomposition_groups_by_sub_question(client: Any, rt: Any) -> None:
    ds = await _dataset(client, retrieval_config={**SEMANTIC, "decompose": True})
    await _upload(client, rt, ds["id"], "北京分公司年假十天。", "bj.txt")
    await _upload(client, rt, ds["id"], "上海分公司年假十二天。", "sh.txt")
    await _upload(client, rt, ds["id"], "食堂中午十二点开饭。", "canteen.txt")
    rt.llm = ScriptedChat({"sub_questions": ["北京分公司年假几天", "上海分公司年假几天"]})
    res = await _hit(client, ds["id"], "北京和上海分公司的年假差几天", cfg=None)
    assert res["sub_questions"] == ["北京分公司年假几天", "上海分公司年假几天"]
    top2 = {r["document_name"]: r["sub_question"] for r in res["records"][:2]}
    assert top2 == {"bj.txt": 0, "sh.txt": 1}


async def test_query_understanding_failure_falls_back(client: Any, rt: Any) -> None:
    ds = await _dataset(client, retrieval_config={**SEMANTIC, "multi_query": True})
    await _upload(client, rt, ds["id"], "报销每周三处理。", "a.txt")
    rt.llm = ScriptedChat(RuntimeError("llm down"))
    res = await _hit(client, ds["id"], "报销什么时候处理", cfg=None)
    assert res["records"] and "error" in res["query_plan"]


# ───────────────────────────────────────────── 结果多样性


async def test_per_document_cap_and_adjacent_merge(client: Any, rt: Any) -> None:
    ds = await _dataset(client)
    text = "报销规则一：发票。\n\n报销规则二：审批。\n\n报销规则三：打款。\n\n无关内容：食堂。"
    await _upload(client, rt, ds["id"], text, "rules.txt")
    await _upload(client, rt, ds["id"], "报销问答：常见问题。", "faq.txt")

    capped = await _hit(client, ds["id"], "报销规则", cfg={**SEMANTIC, "max_per_document": 1})
    assert sorted(r["document_name"] for r in capped["records"]) == ["faq.txt", "rules.txt"]

    merged = await _hit(
        client, ds["id"], "报销规则", cfg={**SEMANTIC, "top_k": 3, "merge_adjacent": True}
    )
    rules = [r for r in merged["records"] if r["document_name"] == "rules.txt"]
    assert len(rules) == 1 and len(rules[0]["merged_segments"]) >= 1
    assert "规则一" in rules[0]["content"] and "规则二" in rules[0]["content"]

    mmr = await _hit(client, ds["id"], "报销规则", cfg={**SEMANTIC, "mmr_enable": True})
    assert len(mmr["records"]) == len({r["segment_uuid"] for r in mmr["records"]})


# ───────────────────────────────────────────── 多知识集压测（2026-12-15）的修复


async def test_query_understanding_breaker_skips_after_failures(client: Any, rt: Any) -> None:
    """模型不可用：失败不重试、连续失败后熔断，冷却期里不再调（缓存命中照常用）。"""
    from atlas_knowledge.models.llm import Breaker

    ds = await _dataset(client, retrieval_config={**SEMANTIC, "multi_query": True})
    await _upload(client, rt, ds["id"], "报销每周三处理。", "a.txt")
    rt.llm = ScriptedChat(RuntimeError("503 no route"))
    rt.query_breaker = Breaker(threshold=2, cooldown_s=60)
    plans = [
        (await _hit(client, ds["id"], q, cfg=None))["query_plan"]
        for q in ("报销什么时候处理", "报销周几处理", "报销哪天处理")
    ]
    assert len(rt.llm.prompts) == 2, "第三次在冷却期里，不再调模型"
    assert "error" in plans[0] and "error" in plans[1]
    assert plans[2] == {"skipped": "模型暂时不可用"}


async def test_query_understanding_times_out_quickly(
    client: Any, rt: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    import time

    class SlowChat(ScriptedChat):
        async def complete(self, messages: list[dict[str, str]], **kw: Any) -> str:
            await asyncio.sleep(5)
            return await super().complete(messages, **kw)

    ds = await _dataset(client, retrieval_config={**SEMANTIC, "multi_query": True})
    await _upload(client, rt, ds["id"], "报销每周三处理。", "a.txt")
    rt.llm = SlowChat({"queries": ["报销时间"]})
    monkeypatch.setattr(rt.settings, "query_timeout_s", 0.2)
    started = time.monotonic()
    res = await _hit(client, ds["id"], "报销什么时候处理", cfg=None)
    assert time.monotonic() - started < 2
    assert res["records"] and "error" in res["query_plan"]


async def test_routing_only_for_many_libraries(client: Any, rt: Any) -> None:
    """查的库不超过挑库门槛（默认 20）时不调模型挑库：全查更快、召回也更全。"""
    ids = []
    for n in range(6):
        ds = await _dataset(client, name=f"库{n}", retrieval_config=SEMANTIC)
        await _upload(client, rt, ds["id"], f"第{n}号库：报销每周三处理。", f"{n}.txt")
        ids.append(ds["id"])
    rt.llm = ScriptedChat({"datasets": [1]})
    r = await client.post(
        "/v1/retrieve", json={"dataset_ids": ids, "query": "报销什么时候处理"}, headers=ALICE
    )
    assert r.status_code == 200 and rt.llm.prompts == []
    assert len({x["dataset_uuid"] for x in r.json()["records"]}) > 1
    r = await client.post(
        "/v1/retrieve",
        json={
            "dataset_ids": ids,
            "query": "报销什么时候处理",
            "retrieval_config": {"routing_threshold": 3},
        },
        headers=ALICE,
    )
    assert len(rt.llm.prompts) == 1 and r.json()["query_plan"]["routed"] == [ids[0]]


async def test_parallel_recall_embeds_the_query_once(client: Any, rt: Any) -> None:
    """多库并发召回：同一个向量模型的查询向量只算一次（并发时缓存来不及生效）。"""
    ids = []
    for n in range(3):
        ds = await _dataset(client, name=f"库{n}", retrieval_config=SEMANTIC)
        await _upload(client, rt, ds["id"], f"第{n}号库：食堂中午十二点开饭。", f"{n}.txt")
        ids.append(ds["id"])
    model = rt.registry.embedding("fastembed", "fake-embedding")
    calls: list[str] = []
    real = model.embed_query

    def counted(text: str) -> list[float]:
        calls.append(text)
        return real(text)

    model.embed_query = counted
    try:
        r = await client.post(
            "/v1/retrieve",
            json={"dataset_ids": ids, "query": "食堂几点开饭（只算一次）"},
            headers=ALICE,
        )
    finally:
        del model.embed_query
    assert r.status_code == 200 and len(r.json()["records"]) == 3
    assert calls == ["食堂几点开饭（只算一次）"]


async def test_many_variants_over_many_libraries_recall_together(client: Any, rt: Any) -> None:
    """多个表述 × 多个库：查询向量一次算完，正文一次查回，不随库数和表述数增长。"""
    from atlas_knowledge.index import embed_cache
    from atlas_knowledge.retrieval import recall

    cfg = {**SEMANTIC, "multi_query": True}
    ids = []
    for n in range(3):
        ds = await _dataset(client, name=f"库{n}", retrieval_config=cfg)
        await _upload(client, rt, ds["id"], f"第{n}号库：食堂中午十二点开饭。", f"{n}.txt")
        ids.append(ds["id"])
    rt.llm = ScriptedChat({"queries": ["午饭时间（合并）", "食堂营业时间（合并）"]})
    embeds: list[list[str]] = []
    contents: list[int] = []
    real_embed, real_texts = embed_cache.CachedEmbedder.embed_queries, recall.point_texts

    async def embed(self: Any, texts: Any) -> Any:
        embeds.append(list(texts))
        return await real_embed(self, texts)

    async def texts_of(session: Any, hits: Any) -> Any:
        contents.append(len(hits))
        return await real_texts(session, hits)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(embed_cache.CachedEmbedder, "embed_queries", embed)
        mp.setattr(recall, "point_texts", texts_of)
        r = await client.post(
            "/v1/retrieve",
            json={
                "dataset_ids": ids,
                "query": "食堂几点开饭（合并）",
                "retrieval_config": {"multi_query": True},
            },
            headers=ALICE,
        )
    assert r.status_code == 200, r.text
    assert {x["dataset_uuid"] for x in r.json()["records"]} == set(ids)
    assert embeds == [["食堂几点开饭（合并）", "午饭时间（合并）", "食堂营业时间（合并）"]]
    assert contents == [9]  # 3 个库 × 3 个表述，各命中 1 条


async def test_embed_queries_caches_each_text(rt: Any) -> None:
    from atlas_knowledge.index.embed_cache import CachedEmbedder

    calls: list[str] = []

    class Model:
        provider, model, dim = "fastembed", f"m-{uuid4().hex[:6]}", 2

        def embed_query(self, text: str) -> list[float]:
            calls.append(text)
            return [float(len(text)), 1.0]

    embedder = CachedEmbedder(Model(), redis=rt.redis)  # type: ignore[arg-type]
    assert await embedder.embed_query("一") == [1.0, 1.0]
    assert await embedder.embed_queries(["一", "二二", "二二"]) == {
        "一": [1.0, 1.0],
        "二二": [2.0, 1.0],
    }
    assert calls == ["一", "二二"]


async def test_new_dataset_defaults_to_hybrid(client: Any) -> None:
    r = await client.post(
        "/v1/datasets", json={"name": "新库", "embedding_model": "fake-embedding"}, headers=ALICE
    )
    cfg = r.json()["retrieval_config"]
    assert cfg["search_method"] == "hybrid_search" and cfg["reranking_enable"]
    # 假向量模型没有校准过的门槛：不开
    assert cfg["score_threshold_enabled"] is False
