"""一个企业、一个向量模型共用一张向量表，按索引版本分区（doc/design/knowledge-shared-collection-design.html）。"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

import pytest
from atlas_knowledge.db.models import IndexVersion
from atlas_knowledge.db.session import get_sessionmaker
from atlas_knowledge.index.share import drop_old_collections, share_collections
from atlas_knowledge.index.vdb import shared_collection_name
from atlas_tenancy import TenantScope
from conftest import (
    OTHER_TENANT,
    TEST_TENANT,
    FakeEmbedding,
    run_indexing,
    run_rebuilds,
    version_store,
)
from sqlalchemy import select, update
from test_index_versions import ALICE, CUSTOM, FakeEmbedding2, _dataset, _hit, _upload

BOB = {"X-Uid": "bob", "X-Tenant-Id": OTHER_TENANT}
LEAVE, EXPENSE = "请假需要提前一天申请。", "报销每周三处理。"


async def _collections(rt: Any) -> list[str]:
    return sorted(c.name for c in (await rt.vectors._client.get_collections()).collections)


async def _versions(client: Any, ds_id: str) -> dict[int, dict[str, Any]]:
    r = await client.get(f"/v1/datasets/{ds_id}/index-versions", headers=ALICE)
    return {v["version"]: v for v in r.json()["data"]}


async def _rebuild_same_model(client: Any, rt: Any, ds_id: str) -> dict[str, Any]:
    r = await client.post(
        f"/v1/datasets/{ds_id}/index-versions",
        json={"embedding_model": "fake-embedding"},
        headers=ALICE,
    )
    assert r.status_code == 202, r.text
    await run_rebuilds(rt)
    return r.json()


async def _old_style(client: Any, rt: Any, *texts: str) -> dict[str, Any]:
    """共用之前建的库：版本用自己的表。"""
    ds = await _dataset(client)
    async with get_sessionmaker()() as s:
        await s.execute(
            update(IndexVersion)
            .where(IndexVersion.dataset_uuid == UUID(ds["id"]))
            .values(shared_collection=None)
        )
        await s.commit()
    for i, text in enumerate(texts):
        await _upload(client, rt, ds["id"], text, f"{i}.txt")
    return ds


def test_names_separate_tenants_and_models() -> None:
    a, b = UUID(TEST_TENANT), UUID(OTHER_TENANT)
    long = "Qwen/" + "很长的名字" * 30 + "x" * 200
    names = {
        shared_collection_name(a, "p", "BAAI/bge-small-zh-v1.5", 512),
        shared_collection_name(b, "p", "BAAI/bge-small-zh-v1.5", 512),
        shared_collection_name(a, "q", "BAAI/bge-small-zh-v1.5", 512),
        shared_collection_name(a, "p", "baai/bge_small_zh_v1_5", 512),
        shared_collection_name(a, "p", "BAAI/bge-small-zh-v1.5", 1024),
        shared_collection_name(a, "p", long, 512),
    }
    assert len(names) == 6
    assert all(len(n) <= 128 and n.replace("_", "").isalnum() and n.isascii() for n in names)


async def test_one_collection_per_tenant_and_model(client: Any, rt: Any) -> None:
    rt.registry.register_embedding(FakeEmbedding2())
    one, two = await _dataset(client), await _dataset(client)
    await _upload(client, rt, one["id"], LEAVE, "a.txt")
    await _upload(client, rt, two["id"], EXPENSE, "a.txt")
    assert len(await _collections(rt)) == 1
    # 各查各的：问的是另一个库里的内容，也只回自己的
    assert await _hit(client, one["id"], EXPENSE) == [LEAVE]
    assert await _hit(client, two["id"], LEAVE) == [EXPENSE]

    # 另一个企业、另一个模型各一张
    r = await client.post(
        "/v1/datasets", json={"name": "制度库", "embedding_model": "fake-embedding"}, headers=BOB
    )
    theirs = r.json()["id"]
    await client.post(
        f"/v1/datasets/{theirs}/documents",
        files=[("files", ("a.txt", LEAVE.encode(), "text/plain"))],
        data={"process_rule": json.dumps(CUSTOM)},
        headers=BOB,
    )
    await run_indexing(rt)
    assert len(await _collections(rt)) == 2
    await client.patch(
        f"/v1/datasets/{one['id']}", json={"embedding_model": "fake-embedding-2"}, headers=ALICE
    )
    await run_rebuilds(rt)
    assert len(await _collections(rt)) == 3
    assert await _hit(client, one["id"], EXPENSE) == [LEAVE]


async def test_shared_collection_is_partitioned_and_compressed(
    client: Any, rt: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    made: dict[str, Any] = {}
    indexes: dict[str, Any] = {}
    q = rt.vectors._client
    create, index = q.create_collection, q.create_payload_index

    async def spy_create(name: str, **kw: Any) -> Any:
        made.update(kw)
        return await create(name, **kw)

    async def spy_index(name: str, key: str, field_schema: Any, **kw: Any) -> Any:
        indexes[key] = field_schema
        return await index(name, key, field_schema=field_schema, **kw)

    monkeypatch.setattr(q, "create_collection", spy_create)
    monkeypatch.setattr(q, "create_payload_index", spy_index)
    ds = await _dataset(client)
    await _upload(client, rt, ds["id"], LEAVE, "a.txt")
    assert (made["hnsw_config"].m, made["hnsw_config"].payload_m) == (0, 16)
    assert made["quantization_config"].scalar.always_ram is True
    assert made["vectors_config"]["dense"].on_disk is True
    assert indexes["index_version"].is_tenant is True and "document_uuid" in indexes


async def test_field_index_is_added_to_a_collection_another_dataset_made(
    client: Any, rt: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """字段定义时表还没有，表又是别的库先建的：自己第一次写入时补上。"""
    keys: list[str] = []
    q = rt.vectors._client
    index = q.create_payload_index

    async def spy(name: str, key: str, **kw: Any) -> Any:
        keys.append(key)
        return await index(name, key, **kw)

    monkeypatch.setattr(q, "create_payload_index", spy)
    mine, other = await _dataset(client), await _dataset(client)
    r = await client.post(
        f"/v1/datasets/{mine['id']}/metadata-fields",
        json={"name": "region", "type": "string"},
        headers=ALICE,
    )
    assert r.status_code == 201, r.text
    await _upload(client, rt, other["id"], EXPENSE, "a.txt")
    assert "meta.region" not in keys
    await _upload(client, rt, mine["id"], LEAVE, "a.txt")
    await _upload(client, rt, mine["id"], EXPENSE, "b.txt")
    assert keys.count("meta.region") == 1, "建过的不再建"


async def test_same_model_versions_live_side_by_side(client: Any, rt: Any) -> None:
    """同一个模型的新旧版本在同一张表里、分段是同一批：互不覆盖，删一个不影响另一个。"""
    ds = await _dataset(client)
    await _upload(client, rt, ds["id"], f"{LEAVE}\n\n{EXPENSE}", "a.txt")
    v2 = await _rebuild_same_model(client, rt, ds["id"])
    old, new = await version_store(rt, ds["id"], 1), await version_store(rt, ds["id"], 2)
    assert old.collection == new.collection and len(await _collections(rt)) == 1
    ids = sorted(await old.point_ids())
    assert len(ids) == 2 and sorted(await new.point_ids()) == ids, "对外都是分段的 uuid"

    vec = FakeEmbedding().embed_query(LEAVE)
    hits = await new.search_by_vector(vec, top_k=10)
    assert sorted(h.id for h in hits) == ids, "只看自己的分区，不会把两个版本的都查出来"
    assert not {"index_version", "point"} & hits[0].payload.keys(), "分区字段不往上带"
    assert (await new.vectors(ids[:1])).keys() == set(ids[:1])

    # 改一个版本的 payload、删一个版本，另一个不动
    await new.set_enabled(ids, False)
    assert await new.search_by_vector(vec, top_k=10) == []
    assert len(await old.search_by_vector(vec, top_k=10)) == 2
    r = await client.delete(f"/v1/datasets/{ds['id']}/index-versions/{v2['id']}", headers=ALICE)
    assert r.status_code == 204
    assert await new.point_ids() == [] and sorted(await old.point_ids()) == ids


async def test_disabling_a_segment_reaches_every_version(client: Any, rt: Any) -> None:
    """重建还没开始（表里还没有新版本的点）时停用分段：不报错；已有的版本都改到。"""
    ds = await _dataset(client)
    doc = await _upload(client, rt, ds["id"], LEAVE, "a.txt")
    base = f"/v1/datasets/{ds['id']}"
    await client.post(
        f"{base}/index-versions", json={"embedding_model": "fake-embedding"}, headers=ALICE
    )
    segs = (await client.get(f"{base}/documents/{doc['id']}/segments", headers=ALICE)).json()
    seg = f"{base}/documents/{doc['id']}/segments/{segs['data'][0]['id']}"
    r = await client.patch(seg, json={"enabled": False}, headers=ALICE)
    assert r.status_code == 200, r.text
    await run_rebuilds(rt)
    vec = FakeEmbedding().embed_query(LEAVE)
    for number in (1, 2):
        store = await version_store(rt, ds["id"], number)
        assert len(await store.point_ids()) == 1
        assert await store.search_by_vector(vec, top_k=5) == []


@pytest.mark.parametrize("method", ["semantic_search", "full_text_search", "hybrid_search"])
async def test_many_datasets_are_searched_in_one_request(
    client: Any, rt: Any, monkeypatch: pytest.MonkeyPatch, method: str
) -> None:
    """20 个库、一个模型：一次批量请求，结果和逐个查一样。"""
    texts = [f"第{i}号制度：请假需要提前{i}天申请。" for i in range(1, 21)]
    ids = []
    for i, text in enumerate(texts):
        ds = await _dataset(client)
        ids.append(ds["id"])
        r = await client.patch(
            f"/v1/datasets/{ds['id']}",
            json={"retrieval_config": {"search_method": method, "top_k": 3}},
            headers=ALICE,
        )
        assert r.status_code == 200, r.text
        await _upload(client, rt, ds["id"], text, f"{i}.txt")

    q = rt.vectors._client
    batches: list[int] = []
    singles: list[str] = []
    batch, single = q.query_batch_points, q.query_points

    async def spy_batch(name: str, requests: Any, **kw: Any) -> Any:
        batches.append(len(requests))
        return await batch(name, requests=requests, **kw)

    async def spy_single(name: str, **kw: Any) -> Any:
        singles.append(name)
        return await single(name, **kw)

    monkeypatch.setattr(q, "query_batch_points", spy_batch)
    monkeypatch.setattr(q, "query_points", spy_single)
    body = {"dataset_ids": ids, "query": "请假要提前几天申请", "retrieval_config": {"top_k": 20}}
    r = await client.post("/v1/retrieve", json=body, headers=ALICE)
    assert r.status_code == 200, r.text
    got = {rec["content"] for rec in r.json()["records"]}
    assert got == set(texts)
    assert batches == [40 if method == "hybrid_search" else 20] and singles == []


async def test_batch_failure_reaches_every_caller(client: Any, rt: Any, monkeypatch: Any) -> None:
    import httpx
    from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

    ids = []
    for text in (LEAVE, EXPENSE):
        ds = await _dataset(client)
        ids.append(ds["id"])
        await _upload(client, rt, ds["id"], text, "a.txt")
    q = rt.vectors._client
    real = q.query_batch_points
    errors: list[Exception] = []

    async def flaky(name: str, **kw: Any) -> Any:
        if errors:
            raise errors.pop(0)
        return await real(name, **kw)

    monkeypatch.setattr(q, "query_batch_points", flaky)

    async def search() -> Any:
        body = {"dataset_ids": ids, "query": "请假"}
        return await client.post("/v1/retrieve", json=body, headers=ALICE)

    cut = ResponseHandlingException(httpx.ReadError("连接断开"))
    errors[:] = [cut]
    r = await search()
    assert r.status_code == 200 and r.json()["records"], "读断重试一次"
    errors[:] = [cut, cut]
    assert (await search()).status_code == 503
    errors[:] = [UnexpectedResponse(404, "Not Found", b"{}", httpx.Headers())]
    r = await search()
    assert r.status_code == 200 and r.json()["records"] == [], "表没了当作没有结果"


# ───────────────────────────────────────────── 搬已有的库


async def test_share_copies_vectors_switches_and_can_roll_back(
    client: Any, rt: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ds = await _old_style(client, rt, f"{LEAVE}\n\n{EXPENSE}", "年假满一年五天。")
    own = f"kb_{ds['id'].replace('-', '')}"
    assert await _collections(rt) == [own]
    old = await version_store(rt, ds["id"])

    with TenantScope.isolated():
        assert await share_collections(rt, get_sessionmaker()) == (1, 0)
        assert await share_collections(rt, get_sessionmaker()) == (0, 0), "正在搬的跳过"
    # 搬的期间新入库的双写
    await _upload(client, rt, ds["id"], "加班需要部门经理审批。", "late.txt")
    # 库里的向量缓存也不看：真的是从旧表拷的
    monkeypatch.setattr(
        "atlas_knowledge.index.loader.VectorIndex.index_segments",
        lambda *a, **k: pytest.fail("搬的时候不该重新向量化"),
    )
    await run_rebuilds(rt)
    monkeypatch.undo()

    versions = await _versions(client, ds["id"])
    assert {n: v["status"] for n, v in versions.items()} == {1: "retired", 2: "active"}
    new = await version_store(rt, ds["id"], 2)
    assert new.shared and sorted(await new.point_ids()) == sorted(await old.point_ids())
    doc = (await old.search_by_vector(FakeEmbedding().embed_query(LEAVE), top_k=1))[0]
    copied = (await new.search_by_vector(FakeEmbedding().embed_query(LEAVE), top_k=1))[0]
    assert copied.id == doc.id and copied.payload == doc.payload
    assert copied.vector == pytest.approx(doc.vector)
    words = await new.points_of(doc.payload["document_uuid"])
    assert all(p.sparse_indices for p in words), "关键词检索的向量也拷了"
    assert (await _hit(client, ds["id"], "请假"))[0] == LEAVE

    # 切回去：旧表一直双写，数据是全的
    await _upload(client, rt, ds["id"], "出差住宿每晚五百元。", "after.txt")
    r = await client.post(
        f"/v1/datasets/{ds['id']}/index-versions/{versions[1]['id']}/activate", headers=ALICE
    )
    assert r.status_code == 200, r.text
    assert (await _hit(client, ds["id"], "出差住宿"))[0].startswith("出差")


async def test_share_reembeds_documents_the_old_collection_lost(client: Any, rt: Any) -> None:
    ds = await _old_style(client, rt, LEAVE, EXPENSE)
    old = await version_store(rt, ds["id"])
    await old.delete_by_ids((await old.point_ids())[:1])
    with TenantScope.isolated():
        await share_collections(rt, get_sessionmaker())
    await run_rebuilds(rt)
    assert len(await (await version_store(rt, ds["id"], 2)).point_ids()) == 2


async def test_old_collections_are_dropped_only_when_told_to(client: Any, rt: Any) -> None:
    moved = await _old_style(client, rt, LEAVE)
    with TenantScope.isolated():
        await share_collections(rt, get_sessionmaker())
    await run_rebuilds(rt)
    still = await _old_style(client, rt, EXPENSE)  # 还没搬的
    name, other = (f"kb_{d['id'].replace('-', '')}" for d in (moved, still))
    with TenantScope.isolated():
        assert await drop_old_collections(rt, get_sessionmaker(), execute=False) == ([name], 0)
        assert name in await _collections(rt), "不带 --yes 只列出来"
        assert await drop_old_collections(rt, get_sessionmaker(), execute=True) == ([name], 0)
        assert await drop_old_collections(rt, get_sessionmaker(), execute=True) == ([], 0)
    left = await _collections(rt)
    assert name not in left and other in left
    assert (await _versions(client, moved["id"]))[1]["status"] == "deleted"
    assert await _hit(client, moved["id"], "请假") == [LEAVE]


# ───────────────────────────────────────────── 不留残余


async def test_points_written_after_the_version_was_deleted_are_removed(
    client: Any, rt: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """重建写到一半版本被删：之后又写进共用表的点要清掉（表还在，不会跟着没）。"""
    from atlas_knowledge.index.rebuild import Rebuilder

    ds = await _dataset(client)
    await _upload(client, rt, ds["id"], LEAVE, "a.txt")
    base = f"/v1/datasets/{ds['id']}/index-versions"
    v2 = (await client.post(base, json={"embedding_model": "fake-embedding"}, headers=ALICE)).json()
    real = Rebuilder._rewrite

    async def deleted_meanwhile(*args: Any, **kw: Any) -> int:
        assert (await client.delete(f"{base}/{v2['id']}", headers=ALICE)).status_code == 204
        return await real(*args, **kw)

    monkeypatch.setattr(Rebuilder, "_rewrite", deleted_meanwhile)
    await run_rebuilds(rt)
    assert await (await version_store(rt, ds["id"], 2)).point_ids() == []
    assert len(await (await version_store(rt, ds["id"], 1)).point_ids()) == 1


async def test_deleting_a_dataset_clears_failed_versions_too(client: Any, rt: Any) -> None:
    ds = await _dataset(client)
    await _upload(client, rt, ds["id"], LEAVE, "a.txt")
    v2 = await _rebuild_same_model(client, rt, ds["id"])
    store = await version_store(rt, ds["id"], 2)
    async with get_sessionmaker()() as s:
        row = await s.scalar(select(IndexVersion).where(IndexVersion.uuid == UUID(v2["id"])))
        assert row is not None
        row.fail("模型不可用")
        await s.commit()
    assert await store.point_ids()
    assert (await client.delete(f"/v1/datasets/{ds['id']}", headers=ALICE)).status_code == 204
    assert await store.point_ids() == []


async def test_drop_shared_finds_collections_without_any_dataset_left(client: Any, rt: Any) -> None:
    """库都删光了，版本行也没了：删企业时照样找得到它的表，别的企业的不动。"""
    ds = await _dataset(client)
    await _upload(client, rt, ds["id"], LEAVE, "a.txt")
    await client.delete(f"/v1/datasets/{ds['id']}", headers=ALICE)
    assert len(await _collections(rt)) == 1
    assert await rt.vectors.drop_shared(uuid4()) == 0
    assert await rt.vectors.drop_shared(UUID(TEST_TENANT)) == 1
    assert await _collections(rt) == []
