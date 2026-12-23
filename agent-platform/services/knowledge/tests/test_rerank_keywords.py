"""加权重排的关键词入库时算好、存进向量库 payload，检索时不再逐个候选分词（一个候选约 2 ms，
查 60 个库的混合检索一次约 3 千个候选）。老数据没有时现算，backfill-keywords 补上。"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from atlas_knowledge.db.models import Dataset
from atlas_knowledge.db.session import get_sessionmaker
from atlas_knowledge.index.keyword import KEYWORDS_PAYLOAD, rerank_keywords
from atlas_knowledge.index.keyword_backfill import backfill_keywords
from atlas_knowledge.index.versions import WriteTargets
from atlas_knowledge.retrieval import rerank
from atlas_tenancy import TenantScope
from qdrant_client import models
from sqlalchemy import select
from test_api import ALICE, CUSTOM, _dataset, _upload

TEXT = "退款政策：七天内可以退款。\n\n请假需要提前一天在系统里申请。\n\n报销每周三处理。"


@pytest.fixture
def extracted(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """检索时现算关键词的候选正文。"""
    seen: list[str] = []

    def spy(text: str) -> list[str]:
        seen.append(text)
        return rerank_keywords(text)

    monkeypatch.setattr(rerank, "rerank_keywords", spy)
    return seen


async def _stores(rt: Any, ds_id: str) -> list[Any]:
    async with get_sessionmaker()() as s:
        row = await s.scalar(select(Dataset).where(Dataset.uuid == UUID(ds_id)))
        assert row is not None
        return await WriteTargets.stores(s, rt, row)


async def _hybrid(client: Any, ds_id: str) -> list[dict[str, Any]]:
    r = await client.post(
        "/v1/retrieve",
        json={"dataset_ids": [ds_id], "query": "请假要提前多久申请"},
        headers=ALICE,
    )
    assert r.status_code == 200, r.text
    return r.json()["records"]


async def test_keywords_are_stored_at_ingest_and_reused(
    client: Any, rt: Any, extracted: list[str]
) -> None:
    ds = await _dataset(client, retrieval_config={"search_method": "hybrid_search"})
    await _upload(client, rt, ds["id"], text=TEXT, process_rule=CUSTOM)
    (store,) = await _stores(rt, ds["id"])
    assert await store.points_missing(KEYWORDS_PAYLOAD, ["kind"]) == []

    records = await _hybrid(client, ds["id"])
    assert records[0]["content"].startswith("请假")
    assert extracted == [], "候选的关键词来自 payload，不再现算"


async def test_old_points_fall_back_and_backfill_fills_them(
    client: Any, rt: Any, extracted: list[str]
) -> None:
    ds = await _dataset(client, retrieval_config={"search_method": "hybrid_search"})
    await _upload(client, rt, ds["id"], text=TEXT, process_rule=CUSTOM)
    (store,) = await _stores(rt, ds["id"])
    # 回到加这个字段之前的样子：point 上没有关键词
    await store._c.delete_payload(
        store.collection, keys=[KEYWORDS_PAYLOAD], points=models.Filter(must=[]), wait=True
    )
    old = await store.points_missing(KEYWORDS_PAYLOAD, ["kind"])
    assert len(old) == 3

    before = await _hybrid(client, ds["id"])
    assert len(extracted) == 3, "老数据：重排时现算"

    with TenantScope.isolated():
        assert await backfill_keywords(rt, get_sessionmaker()) == 1
        assert await backfill_keywords(rt, get_sessionmaker()) == 1, "能重做"
    assert await store.points_missing(KEYWORDS_PAYLOAD, ["kind"]) == []

    extracted.clear()
    after = await _hybrid(client, ds["id"])
    assert extracted == []
    # 补上的关键词和现算的一样：排序、分数都不变
    assert [(r["segment_uuid"], r["score"]) for r in after] == [
        (r["segment_uuid"], r["score"]) for r in before
    ]
