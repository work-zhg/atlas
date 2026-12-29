from __future__ import annotations

import io
import json
from typing import Any

import httpx
import pytest
from atlas_knowledge.errors import Invalid
from atlas_knowledge.index.keyword import Bm25Encoder, tokenize
from atlas_knowledge.index.vdb import QdrantSearch, VectorFactory
from atlas_knowledge.parse.extractor import extract
from atlas_knowledge.ragdoc import Document
from atlas_knowledge.retrieval.rerank import reorder, weight_rerank
from atlas_knowledge.segment.cleaner import clean
from atlas_knowledge.segment.index_processor import AUTOMATIC_RULES, Chunker
from atlas_knowledge.segment.splitter import RecursiveSplitter
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse


def test_splitter_respects_size_and_overlap() -> None:
    text = "。".join(f"第{i}句话讲的是知识库的分段规则" for i in range(200))
    sp = RecursiveSplitter(chunk_size=100, chunk_overlap=20, fixed_separator="\n")
    chunks = sp.split_text(text)
    assert len(chunks) > 10
    assert all(len(c) <= 100 for c in chunks)
    assert any(chunks[i][-10:] in chunks[i + 1] for i in range(len(chunks) - 1))


def test_splitter_fixed_separator_first() -> None:
    sp = RecursiveSplitter(chunk_size=500, fixed_separator="\\n\\n")
    assert sp.split_text("甲段\n\n乙段\n\n丙段") == ["甲段", "乙段", "丙段"]


def test_splitter_literal_separator_not_regex() -> None:
    sp = RecursiveSplitter(chunk_size=12, fixed_separator="", separators=[". ", ""])
    out = sp.split_text("ab cd ef gh. ij kl mn op")
    assert out[0].startswith("ab cd ef gh")


def test_cleaner_rules() -> None:
    rules = {
        "pre_processing_rules": [
            {"id": "remove_extra_spaces", "enabled": True},
            {"id": "remove_urls_emails", "enabled": True},
        ]
    }
    raw = "a\n\n\n\nb   c\x07 联系 x@y.com 见 https://e.com/x 与 [文档](https://d.com/a)"
    out = clean(raw, rules)
    assert "\n\n\n" not in out
    assert "b c" in out
    assert "\x07" not in out
    assert "x@y.com" not in out and "https://e.com" not in out
    assert "[文档](https://d.com/a)" in out


def test_normalize_rules() -> None:
    mode, rules = Chunker.normalize_rule("automatic", None, doc_form="text_model", max_length=4000)
    assert mode == "automatic" and rules == AUTOMATIC_RULES
    with pytest.raises(Invalid):
        Chunker.normalize_rule(
            "custom",
            {"segmentation": {"separator": "\n", "max_tokens": 10}},
            doc_form="text_model",
            max_length=4000,
        )
    _, h = Chunker.normalize_rule(
        "hierarchical", {"parent_mode": "full_doc"}, doc_form="hierarchical_model", max_length=4000
    )
    assert h["parent_mode"] == "full_doc" and "segmentation" not in h


def test_parent_child_transform() -> None:
    body = "\n\n".join("\n".join(f"第{p}段第{c}行内容" * 3 for c in range(5)) for p in range(3))
    _, rules = Chunker.normalize_rule(
        "hierarchical",
        {
            "parent_mode": "paragraph",
            "segmentation": {"separator": "\\n\\n", "max_tokens": 500},
            "subchunk_segmentation": {"separator": "\\n", "max_tokens": 60},
        },
        doc_form="hierarchical_model",
        max_length=4000,
    )
    parents = Chunker.transform_text([Document(body)], doc_form="hierarchical_model", rules=rules)
    assert len(parents) == 3
    assert all(p.children and len(p.children) == 5 for p in parents)

    _, full = Chunker.normalize_rule(
        "hierarchical", {"parent_mode": "full_doc"}, doc_form="hierarchical_model", max_length=4000
    )
    (only,) = Chunker.transform_text([Document(body)], doc_form="hierarchical_model", rules=full)
    assert only.children and len(only.children) >= 3


def test_extractors() -> None:
    import docx
    import openpyxl

    d = docx.Document()
    d.add_heading("退款政策", level=1)
    d.add_paragraph("七天内可以无理由退款。")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "项目", "时限"
    t.cell(1, 0).text, t.cell(1, 1).text = "退款", "7天"
    buf = io.BytesIO()
    d.save(buf)
    (doc,) = extract("policy.docx", buf.getvalue())
    assert "# 退款政策" in doc.page_content and "| 退款 | 7天 |" in doc.page_content

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["问题", "答案"])
    ws.append(["怎么退款", "联系客服"])
    buf = io.BytesIO()
    wb.save(buf)
    (sheet,) = extract("faq.xlsx", buf.getvalue())
    assert '"问题":"怎么退款"' in sheet.page_content

    (csv_doc,) = extract("a.csv", "名称,价格\n苹果,3\n".encode())
    assert '"名称":"苹果";"价格":"3"' in csv_doc.page_content

    (html,) = extract(
        "a.html", b"<html><script>x()</script><body><p>\xe6\xad\xa3\xe6\x96\x87</p></body></html>"
    )
    assert html.page_content == "正文"

    (gbk,) = extract("a.txt", "中文编码测试，这是一段比较长的中文文本用于识别编码。".encode("gbk"))
    assert "中文编码" in gbk.page_content

    with pytest.raises(Invalid):
        extract("a.exe", b"x")


def test_bm25_tokens() -> None:
    assert "退款" in tokenize("如何申请退款？")
    idx, val = Bm25Encoder.document("退款 退款 发票")
    assert len(idx) == 2 and max(val) > min(val)
    q_idx, q_val = Bm25Encoder.query("退款的流程")
    assert q_val == [1.0] * len(q_idx)


def test_reorder() -> None:
    assert reorder([1, 2, 3, 4, 5]) == [1, 3, 5, 4, 2]


async def test_collection_created_by_another_worker_meanwhile() -> None:
    from atlas_knowledge.index.vdb.qdrant import QdrantStore
    from qdrant_client import AsyncQdrantClient

    client = AsyncQdrantClient(location=":memory:")
    assert await QdrantStore(client, "kb_race").create(8) is True
    late = QdrantStore(client, "kb_race")
    seen_absent = False

    async def stale_exists(name: str) -> bool:
        nonlocal seen_absent
        if not seen_absent:
            seen_absent = True
            return False
        return await AsyncQdrantClient.collection_exists(client, name)

    client.collection_exists = stale_exists  # type: ignore[method-assign]
    assert await late.create(8) is False
    with pytest.raises(RuntimeError):
        await QdrantStore(_Broken(), "kb_none").create(8)
    await client.close()


class _Broken:
    async def collection_exists(self, name: str) -> bool:
        return False

    async def create_collection(self, *a: object, **kw: object) -> None:
        raise RuntimeError("qdrant down")


def test_breaker_opens_after_consecutive_failures_and_cools_down() -> None:
    from atlas_knowledge.models.llm import Breaker

    now = [0.0]
    b = Breaker(threshold=2, cooldown_s=60, clock=lambda: now[0])
    b.failed()
    b.succeeded()
    b.failed()
    assert not b.is_open
    b.failed()
    assert b.is_open
    now[0] = 59
    assert b.is_open
    now[0] = 61
    assert not b.is_open, "冷却过后放行"


async def test_new_dataset_defaults_to_hybrid_with_calibrated_threshold() -> None:
    from atlas_knowledge.dataset.retrieval_config import (
        HYBRID_THRESHOLDS,
        SEMANTIC_THRESHOLDS,
        RetrievalConfig,
        suggested_thresholds,
    )

    class Config:
        def __init__(self, **values: dict[str, float]) -> None:
            self.values = values

        async def get_many(self, *keys: Any) -> tuple[Any, ...]:
            return tuple(self.values.get(key.name, key.default) for key in keys)

    builtin = Config()
    bge = await suggested_thresholds(builtin, "BAAI/bge-small-zh-v1.5")
    cfg = RetrievalConfig.for_new_dataset(None, suggested=bge)
    assert cfg["search_method"] == "hybrid_search" and cfg["reranking_enable"]
    assert (cfg["score_threshold_enabled"], cfg["score_threshold"]) == (True, 0.42)
    cfg = RetrievalConfig.for_new_dataset({"search_method": "semantic_search"}, suggested=bge)
    assert (cfg["score_threshold_enabled"], cfg["score_threshold"]) == (True, 0.55)
    cfg = RetrievalConfig.for_new_dataset({"score_threshold_enabled": False}, suggested=bge)
    assert cfg["score_threshold_enabled"] is False
    other = RetrievalConfig.for_new_dataset(
        None, suggested=await suggested_thresholds(builtin, "fake-embedding")
    )
    assert other["search_method"] == "hybrid_search" and not other["score_threshold_enabled"]
    q4b = await suggested_thresholds(builtin, "qwen3-embedding-4b")
    assert q4b == {"semantic_search": 0.5}
    assert not RetrievalConfig.for_new_dataset(None, suggested=q4b)["score_threshold_enabled"]
    ft = RetrievalConfig.for_new_dataset({"search_method": "full_text_search"}, suggested=bge)
    assert not ft["score_threshold_enabled"]
    ops = Config(
        **{
            SEMANTIC_THRESHOLDS.name: {"new-embed": 0.6},
            HYBRID_THRESHOLDS.name: {"new-embed": 0.4},
        }
    )
    assert await suggested_thresholds(ops, "new-embed") == {
        "semantic_search": 0.6,
        "hybrid_search": 0.4,
    }


def test_web_page_is_read_as_text() -> None:
    from atlas_knowledge.parse import ParserRouter

    ir = ParserRouter.parse("a.html", "<h1>标题</h1><p>正文</p><script>x</script>".encode())
    assert ir.blocks[0].text == "# 标题\n\n正文" and ir.meta["parser"] == "html"


def test_markdown_frontmatter_and_html_comments() -> None:
    from atlas_knowledge.parse import ParserRouter

    md = (
        "---\n"
        'title: "Java 线程池详解"\n'
        "description: 讲线程池的参数和原理。\n"
        "tag:\n  - Java并发\nhead:\n  - - meta\n    - name: keywords\n      content: a,b\n"
        "---\n\n"
        "<!-- markdownlint-disable MD024 -->\n\n"
        "## 线程池介绍\n\n池化技术<!-- 行内 -->很常见。\n\n"
        "```html\n<!-- 代码里的注释留着 -->\n```\n"
        "<!-- @include: @article-footer.snippet.md -->\n"
    )
    ir = ParserRouter.parse("java-thread-pool-summary.md", md.encode())
    text = ir.blocks[0].text
    assert ir.meta["title"] == "Java 线程池详解"
    assert text.startswith("讲线程池的参数和原理。"), "description 作正文第一段"
    assert "head:" not in text and "keywords" not in text and "markdownlint" not in text
    assert "@include" not in text and "池化技术很常见。" in text
    assert "<!-- 代码里的注释留着 -->" in text
    plain = ParserRouter.parse("a.md", "正文\n\n---\n\n不是 frontmatter\n---\n".encode())
    assert "title" not in plain.meta and plain.blocks[0].text.startswith("正文")


class _FakeQdrant:
    def __init__(self, answers: list[Any], exists: bool = True) -> None:
        self.answers = answers
        self.exists = exists
        self.exists_calls = 0
        self.asked: list[dict[str, Any]] = []

    async def collection_exists(self, name: str) -> bool:
        self.exists_calls += 1
        return self.exists

    def search(self) -> Any:
        def answer(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/collections/kb_a/points/query/batch"
            self.asked.append(json.loads(request.content))
            found = self.answers.pop(0) if self.answers else 200
            if isinstance(found, Exception):
                raise found
            point = {"id": "p1", "version": 3, "score": 0.9, "payload": {"kind": "segment"}}
            count = len(self.asked[-1]["searches"])
            return httpx.Response(found, json={"result": [{"points": [point]}] * count})

        transport = httpx.MockTransport(answer)
        return QdrantSearch(httpx.AsyncClient(base_url="http://vdb", transport=transport))


async def test_vector_reads_retry_once_cache_existence_and_treat_404_as_empty() -> None:
    client = _FakeQdrant([httpx.ReadError("连接断开")])
    vectors = VectorFactory(client, client.search())
    store = vectors.for_collection("kb_a")
    (hit,) = await store.search_by_vector([0.1], top_k=4, with_vectors=False)
    assert (hit.id, hit.score, hit.similarity, hit.vector) == ("p1", 0.9, 0.9, None)
    assert hit.payload == {"kind": "segment"} and len(client.asked) == 2, "读断后重试一次"
    (asked,) = client.asked[0]["searches"]
    assert asked["with_vector"] is False and asked["query"] == [0.1] and asked["limit"] == 4
    assert "score_threshold" not in asked and "params" not in asked
    await vectors.for_collection("kb_a").search_by_vector([0.1], top_k=4)
    assert client.exists_calls == 1, "确认存在过就不再问"

    client.answers = [httpx.ReadError("x"), httpx.ConnectError("x")]
    with pytest.raises(ResponseHandlingException):
        await store.search_by_vector([0.1], top_k=4)
    client.answers = [500]
    with pytest.raises(UnexpectedResponse):
        await store.search_by_vector([0.1], top_k=4)

    client.answers = [404]
    assert await store.search_by_vector([0.1], top_k=4) == []
    assert "kb_a" not in vectors._known
    client.exists, before = False, len(client.asked)
    assert await store.search_by_vector([0.1], top_k=4) == [] and len(client.asked) == before


async def test_full_text_hits_carry_vectors_but_no_similarity() -> None:
    client = _FakeQdrant([])
    vectors = VectorFactory(client, client.search())
    store = vectors.for_collection("kb_a", "00000000-0000-0000-0000-000000000001")
    (hit,) = await store.search_by_full_text([7], [1.0], top_k=2)
    assert hit.similarity is None
    (asked,) = client.asked[0]["searches"]
    assert asked["query"] == {"indices": [7], "values": [1.0]} and asked["with_vector"] == ["dense"]
    own = {"key": "index_version", "match": {"value": "00000000-0000-0000-0000-000000000001"}}
    assert asked["filter"]["must"][0] == own


def test_weights_use_known_similarity_and_compute_the_rest() -> None:
    known = Document(page_content="甲", similarity=0.5)
    far = Document(page_content="乙", vector=[0.0, 2.0])
    near = Document(page_content="丙", vector=[3.0, 0.0])
    empty = Document(page_content="丁", vector=[0.0, 0.0])
    ranked = weight_rerank(
        "无关", [1.0, 0.0], [far, known, near, empty], vector_weight=1.0, keyword_weight=0.0
    )
    assert [d.page_content for d in ranked] == ["丙", "甲", "乙", "丁"]
    assert [d.metadata["score"] for d in ranked] == [1.0, 0.5, 0.0, 0.0]


def test_a_document_that_names_the_code_in_the_query_ranks_first() -> None:
    def doc(text: str, vector: list[float]) -> Document:
        return Document(page_content=text, metadata={}, vector=vector)

    named = doc("差旅报销按 HR-2024-017 执行，" + "住宿标准见附件。" * 40, [0.55, 0.835])
    near = doc("人事制度汇编 HR-2023-004", [0.6, 0.8])
    ranked = weight_rerank(
        "HR-2024-017", [1.0, 0.0], [near, named], vector_weight=0.7, keyword_weight=0.3
    )
    assert ranked[0] is named and named.metadata["score"] >= 0.42
    plain = doc("差旅报销", [0.55, 0.835])
    weight_rerank("怎么报销", [1.0, 0.0], [plain], vector_weight=0.7, keyword_weight=0.3)
    assert plain.metadata["score"] < 0.7
