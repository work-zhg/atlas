from __future__ import annotations

import asyncio
import logging
import re
import uuid
from typing import Any

from ..dataset.enhancements import Enhancements
from ..models.llm import ChatModel
from ..parse.docir import DocIR, EnhanceStats, table_markdown
from ..ragdoc import Document, text_hash
from .enhance_cache import EnhanceCache

__all__ = ["Enhancer"]

logger = logging.getLogger(__name__)

_TABLE = re.compile(r"(^\|.*\|[ \t]*$\n?)+", re.M)
_SEPARATOR = re.compile(r"^[\s|:\-]+$")

_CONTEXT_PROMPT = """下面是一份文档，以及其中的一个片段。
请用一两句话说明这个片段在整份文档中的位置与主题，帮助检索时理解它
（例如它属于哪个制度的哪一部分、讲的是什么对象）。用文档的语言写，只输出这一两句话，不要复述片段内容。

<document>
{document}
</document>

<chunk>
{chunk}
</chunk>"""

_TABLE_PROMPT = """下面是一张表格（Markdown）及它所在的章节。请写一段 100 字以内的摘要：表格的主题、
有哪些维度（列）、覆盖哪些对象（行），以及最大 / 最小 / 最值得注意的数值。
用表格的语言写，只输出摘要。

章节：{path}

{table}"""

_CONTEXT_VERSION = text_hash(_CONTEXT_PROMPT)[:12]
_TABLE_VERSION = text_hash(_TABLE_PROMPT)[:12]


class Enhancer:
    @staticmethod
    def tables(ir: DocIR) -> list[list[list[str]]]:
        out: list[list[list[str]]] = []
        for b in ir.blocks:
            if b.type == "table" and b.table and b.table.get("rows"):
                out.append([[str(c or "") for c in r] for r in b.table["rows"]])
            elif b.type == "text":
                for m in _TABLE.finditer(b.text):
                    rows = [
                        [c.strip() for c in ln.strip().strip("|").split("|")]
                        for ln in m.group(0).splitlines()
                        if ln.strip() and not _SEPARATOR.match(ln)
                    ]
                    if rows:
                        out.append(rows)
        return out

    @staticmethod
    async def enhance(
        nodes: list[Document],
        *,
        full_text: str,
        tables: list[list[list[str]]] | None = None,
        cfg: Enhancements,
        llm: ChatModel | None,
        cache: EnhanceCache | None = None,
        doc_chars: int = 30_000,
        concurrency: int = 4,
    ) -> EnhanceStats:
        stats: EnhanceStats = {"contextual": 0, "table_summaries": 0, "failed": 0}
        if llm is None or not (cfg["contextual"] or cfg["table_summary"]):
            return stats
        sem = asyncio.Semaphore(max(1, concurrency))
        doc_hash = text_hash(full_text)

        jobs: list[tuple[str, str, int, Any]] = []
        if cfg["contextual"]:
            for node in nodes:
                excerpt = _doc_excerpt(full_text, node.page_content, doc_chars)
                key = (
                    f"ctx:{llm.model}:{_CONTEXT_VERSION}:{doc_hash}:{text_hash(node.page_content)}"
                )
                prompt = _CONTEXT_PROMPT.format(document=excerpt, chunk=node.page_content[:4000])
                jobs.append((key, prompt, 160, _context_into(node, stats)))
        if cfg["table_summary"]:
            min_rows = cfg["table_summary_min_rows"]
            for rows in tables or []:
                owner = _owner(nodes, rows) if len(rows) - 1 >= min_rows else None
                if owner is None:
                    continue
                table = table_markdown(rows)
                path = " > ".join(owner.metadata.get("title_path") or [])
                key = f"tbl:{llm.model}:{_TABLE_VERSION}:{text_hash(path + table)}"
                prompt = _TABLE_PROMPT.format(path=path or "（无）", table=table[:6000])
                jobs.append((key, prompt, 300, _summary_into(owner, path, stats)))
        if not jobs:
            return stats

        hits = await cache.get_many(k for k, *_ in jobs) if cache is not None else {}

        async def run(key: str, prompt: str, max_tokens: int, use: Any) -> None:
            value = hits.get(key)
            if value is None:
                try:
                    async with sem:
                        raw = await llm.complete(
                            [{"role": "user", "content": prompt}], max_tokens=max_tokens
                        )
                    value = raw.strip() or None
                except Exception:
                    logger.warning("入库增强的 LLM 调用失败，这一项跳过", exc_info=True)
                    value = None
                if value and cache is not None:
                    await cache.put(key, value)
            if value:
                use(value)
            else:
                stats["failed"] += 1

        # 逐个：每段各调一次模型；并发有上限（sem），缓存里有的先一次取齐了
        await asyncio.gather(*(run(*job) for job in jobs))
        return stats

    @staticmethod
    def apply_context(nodes: list[Document]) -> None:
        for node in nodes:
            extra = node.metadata.pop("llm_context", None)
            if not extra:
                continue
            node.metadata["context"] = "\n".join(
                p for p in (node.metadata.get("context"), extra) if p
            )
            for child in node.children or []:
                child.metadata["context"] = "\n".join(
                    p for p in (child.metadata.get("context"), extra) if p
                )


def _owner(nodes: list[Document], rows: list[list[str]]) -> Document | None:
    cells = {c for r in rows[1:] for c in r if len(c) >= 2}
    best, best_score = None, 0
    for node in nodes:
        score = sum(1 for c in cells if c in node.page_content)
        if score > best_score:
            best, best_score = node, score
    return best


def _doc_excerpt(full: str, chunk: str, limit: int) -> str:
    if len(full) <= limit:
        return full
    pos = full.find(chunk[:80])
    if pos < 0:
        return full[:limit]
    start = max(0, pos - limit // 2)
    return full[start : start + limit]


def _context_into(node: Document, stats: EnhanceStats) -> Any:
    def use(value: str) -> None:
        node.metadata["llm_context"] = value[:400]
        stats["contextual"] += 1

    return use


def _summary_into(node: Document, path: str, stats: EnhanceStats) -> Any:
    def use(value: str) -> None:
        node.children = [
            *(node.children or []),
            Document(
                page_content=value,
                metadata={
                    "doc_id": str(uuid.uuid4()),
                    "doc_hash": text_hash(value),
                    "context": node.metadata.get("context") or path,
                    "type": "summary",
                },
            ),
        ]
        stats["table_summaries"] += 1

    return use
