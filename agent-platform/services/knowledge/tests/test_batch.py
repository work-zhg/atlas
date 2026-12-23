"""批量操作的成本不随个数增长：数库语句、向量库请求、问用户中心的次数（不许循环调用，2026-12-21）。"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

from atlas_knowledge.db.models import ChildChunk, Document, Retrieval, Segment
from atlas_knowledge.db.session import get_engine, get_sessionmaker
from conftest import run_indexing
from sqlalchemy import event, func, select

ALICE = {"X-Uid": "alice"}
RULE = """{"mode": "hierarchical", "rules": {
  "pre_processing_rules": [],
  "segmentation": {"separator": "\\n\\n", "max_tokens": 200, "chunk_overlap": 0},
  "parent_mode": "paragraph",
  "subchunk_segmentation": {"separator": "\\n", "max_tokens": 80, "chunk_overlap": 0}}}"""


@contextmanager
def _statements() -> Iterator[list[str]]:
    seen: list[str] = []

    def record(_c: Any, _cur: Any, sql: str, *_: Any) -> None:
        seen.append(sql)

    engine = get_engine().sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", record)


@contextmanager
def _vector_calls(rt: Any) -> Iterator[list[str]]:
    """数写向量库的请求。"""
    client = rt.vectors._client
    seen: list[str] = []
    names = ("delete", "set_payload", "delete_payload", "batch_update_points", "upsert")
    originals = {n: getattr(client, n) for n in names}

    def wrap(name: str) -> Any:
        async def call(*a: Any, **kw: Any) -> Any:
            seen.append(name)
            return await originals[name](*a, **kw)

        return call

    for n in names:
        setattr(client, n, wrap(n))
    try:
        yield seen
    finally:
        for n in names:
            setattr(client, n, originals[n])


async def _dataset(client: Any, name: str = "制度库", **body: Any) -> str:
    r = await client.post(
        "/v1/datasets",
        json={"name": name, "embedding_model": "fake-embedding", **body},
        headers=ALICE,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _docs(client: Any, rt: Any, ds: str, count: int, tag: str) -> list[str]:
    files = [
        (
            "files",
            (
                f"{tag}{i}.md",
                f"第{i}条 {tag}请假\n提前申请\n\n第二段 {tag}报销".encode(),
                "text/markdown",
            ),
        )
        for i in range(count)
    ]
    r = await client.post(
        f"/v1/datasets/{ds}/documents",
        files=files,
        data={"process_rule": RULE, "doc_form": "hierarchical_model"},
        headers=ALICE,
    )
    assert r.status_code == 201, r.text
    await run_indexing(rt)
    return [d["id"] for d in r.json()["documents"]]


async def _action(client: Any, ds: str, action: str, ids: list[str]) -> None:
    r = await client.post(
        f"/v1/datasets/{ds}/documents-status/{action}", json={"document_ids": ids}, headers=ALICE
    )
    assert r.status_code == 200, r.text


async def _left(model: Any, ds: str) -> int:
    async with get_sessionmaker()() as s:
        return int(
            await s.scalar(
                select(func.count()).select_from(model).where(model.dataset_uuid == UUID(ds))
            )
            or 0
        )


async def test_deleting_documents_costs_the_same_for_one_and_many(client: Any, rt: Any) -> None:
    ds = await _dataset(client)
    one = await _docs(client, rt, ds, 1, "甲")
    many = await _docs(client, rt, ds, 6, "乙")
    keep = await _docs(client, rt, ds, 1, "丙")

    with _statements() as few_sql, _vector_calls(rt) as few_vec:
        await _action(client, ds, "delete", one)
    with _statements() as sql, _vector_calls(rt) as vec:
        await _action(client, ds, "delete", many)
    assert len(sql) == len(few_sql)
    assert vec == few_vec == ["delete"]

    # 删干净、不误删：库行、子块、向量、文件都只剩留下的那份
    assert await _left(Document, ds) == 1
    assert await _left(Segment, ds) > 0
    async with get_sessionmaker()() as s:
        owners = set((await s.scalars(select(ChildChunk.document_uuid).distinct())).all())
    assert owners == {UUID(keep[0])}
    assert {k.split(f"{ds}/")[1].split("/")[0] for k in rt.storage.objects} == {keep[0]}
    collection = next(iter((await rt.vectors._client.get_collections()).collections)).name
    points, _ = await rt.vectors._client.scroll(collection, limit=100)
    assert points and {p.payload["document_uuid"] for p in points} == {keep[0]}
    # 正在入库的任务会看到暂停标记
    assert await rt.redis.exists(*(f"kb:doc:{d}:paused" for d in many)) == len(many)


async def test_enabling_documents_costs_the_same_for_one_and_many(client: Any, rt: Any) -> None:
    ds = await _dataset(client)
    ids = await _docs(client, rt, ds, 6, "甲")
    with _vector_calls(rt) as few:
        await _action(client, ds, "disable", ids[:1])
    with _vector_calls(rt) as vec:
        await _action(client, ds, "disable", ids[1:])
    assert vec == few

    async def found() -> int:
        r = await client.post(
            f"/v1/datasets/{ds}/hit-testing", json={"query": "请假报销"}, headers=ALICE
        )
        return len(r.json()["records"])

    assert await found() == 0
    await _action(client, ds, "enable", ids)
    assert await found() > 0


async def test_retry_clears_pause_marks_together(client: Any, rt: Any) -> None:
    from sqlalchemy import update

    ds = await _dataset(client)
    ids = await _docs(client, rt, ds, 3, "甲")
    async with get_sessionmaker()() as s:
        await s.execute(update(Document).values(indexing_status="error", error="坏了"))
        await s.commit()
    for d in ids:
        await rt.redis.set(f"kb:doc:{d}:paused", "1")
    await _action(client, ds, "retry", ids)
    assert await rt.redis.exists(*(f"kb:doc:{d}:paused" for d in ids)) == 0
    assert sorted(rt.dispatcher.queued) == sorted(ids)


async def test_searching_many_datasets_asks_the_user_center_once(client: Any, rt: Any) -> None:
    libraries = [await _dataset(client, f"库{i}") for i in range(5)]
    await _docs(client, rt, libraries[0], 1, "甲")

    async def search(ids: list[str]) -> tuple[int, int, str]:
        rt.perms.calls.clear()
        with _statements() as sql:
            r = await client.post(
                "/v1/retrieve", json={"query": "请假", "dataset_ids": ids}, headers=ALICE
            )
        assert r.status_code == 200, r.text
        asked = [q for q in sql if "FROM kb_dataset" in q and "kb_dataset.name" in q]
        return rt.perms.calls["levels"], len(asked), r.json()["retrieval_id"]

    assert (await search(libraries[:1]))[:2] == (1, 1)
    asked, loaded, retrieval = await search(libraries)
    assert (asked, loaded) == (1, 1)

    # 看检索记录：五个库也只问一次
    rt.perms.calls.clear()
    r = await client.get(f"/v1/retrievals/{retrieval}", headers=ALICE)
    assert r.status_code == 200, r.text
    assert rt.perms.calls["levels"] == 1
    # 少一个库的权限就不给看
    rt.perms.rows[libraries[3]].clear()
    r = await client.get(f"/v1/retrievals/{retrieval}", headers=ALICE)
    assert r.status_code == 404


async def test_deleting_a_dataset_keeps_retrievals_shared_with_others(client: Any, rt: Any) -> None:
    a, b = await _dataset(client, "甲库"), await _dataset(client, "乙库")
    await _docs(client, rt, a, 1, "甲")
    ids = {}
    for name, picked in {"own": [a], "shared": [a, b], "other": [b]}.items():
        r = await client.post(
            "/v1/retrieve", json={"query": "请假", "dataset_ids": picked}, headers=ALICE
        )
        assert r.status_code == 200, r.text
        ids[name] = UUID(r.json()["retrieval_id"])
    r = await client.delete(f"/v1/datasets/{a}", headers=ALICE)
    assert r.status_code < 300, r.text
    async with get_sessionmaker()() as s:
        left = set((await s.scalars(select(Retrieval.uuid))).all())
    assert left == {ids["shared"], ids["other"]}


async def test_stalled_documents_are_the_ones_nobody_holds(client: Any, rt: Any) -> None:
    from atlas_knowledge.document.runner import StallSweeper
    from atlas_tenancy import TenantScope
    from sqlalchemy import update

    ds = await _dataset(client)
    ids = await _docs(client, rt, ds, 4, "甲")
    async with get_sessionmaker()() as s:
        await s.execute(update(Document).values(indexing_status="indexing"))
        await s.commit()
    await rt.redis.set(f"kb:doc:{ids[0]}:indexing", "someone", ex=60)
    with TenantScope.isolated():
        assert set(await StallSweeper(rt, get_sessionmaker()).recover()) == set(ids[1:])
