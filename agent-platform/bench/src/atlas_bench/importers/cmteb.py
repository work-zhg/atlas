from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

from ..scoring.matching import normalize

__all__ = ["MAX_CHARS", "PER_FILE", "SUBSETS", "dataset_name", "import_cmteb", "write_dataset"]

SUBSETS = (
    "T2Retrieval",
    "MMarcoRetrieval",
    "DuRetrieval",
    "CovidRetrieval",
    "CmedqaRetrieval",
    "EcomRetrieval",
    "MedicalRetrieval",
    "VideoRetrieval",
)
MAX_CHARS = 4000
PER_FILE = 1000

_BLANK_LINES = re.compile(r"\n\s*\n")


def dataset_name(subset: str) -> str:
    return "cmteb-" + subset.removesuffix("Retrieval").lower()


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return _BLANK_LINES.sub("\n", text).strip()


def write_dataset(
    root: Path,
    *,
    name: str,
    version: str,
    source: dict[str, Any],
    passages: Iterable[tuple[str, str]],
    queries: Iterable[tuple[str, str]],
    qrels: Iterable[tuple[str, str, int]],
    per_file: int = PER_FILE,
    max_chars: int = MAX_CHARS,
) -> dict[str, int]:
    if root.exists():
        raise FileExistsError(f"{root} 已存在：要重新导入先删掉它")
    docs_dir = root / "docs"
    docs_dir.mkdir(parents=True)

    stats: Counter[str] = Counter()
    where: dict[str, tuple[str, str]] = {}
    seen: Counter[str] = Counter()
    documents: list[dict[str, str]] = []
    batch: list[str] = []

    def doc_id() -> str:
        return f"part-{len(documents) + 1:05d}.txt"

    def flush() -> None:
        path = docs_dir / doc_id()
        path.write_text("\n\n".join(batch) + "\n", encoding="utf-8")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        documents.append({"doc_id": path.name, "path": f"docs/{path.name}", "sha256": digest})
        batch.clear()

    for pid, raw in passages:
        text = _clean(raw)
        if len(text) > max_chars:
            text = text[:max_chars].rstrip()
            stats["truncated_passages"] += 1
        key = normalize(text)
        if not key:
            stats["empty_passages"] += 1
            continue
        seen[key] += 1
        where[str(pid)] = (doc_id(), text)
        batch.append(text)
        if len(batch) >= per_file:
            flush()
    if batch:
        flush()
    stats["passages"] = len(where)
    stats["files"] = len(documents)
    stats["duplicate_passages"] = sum(n - 1 for n in seen.values())

    relevant: dict[str, list[str]] = defaultdict(list)
    for qid, pid, score in qrels:
        if score > 0:
            relevant[str(qid)].append(str(pid))
    lines = []
    for qid, text in queries:
        qid = str(qid)
        pids = list(dict.fromkeys(relevant.get(qid, ())))
        found = [p for p in pids if p in where]
        stats["qrels_missing_passage"] += len(pids) - len(found)
        if not found or not text.strip():
            stats["queries_skipped"] += 1
            continue
        stats["evidence"] += len(found)
        lines.append(
            json.dumps(
                {
                    "id": qid,
                    "split": "test",
                    "lang": "zh",
                    "task": "retrieval",
                    "question": text.strip(),
                    "evidence": [
                        {"doc_id": where[p][0], "quote": where[p][1], "passage_id": p}
                        for p in found
                    ],
                    "unanswerable": False,
                },
                ensure_ascii=False,
            )
        )
    (root / "questions.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    stats["queries"] = len(lines)

    out = {k: int(v) for k, v in sorted(stats.items())}
    manifest = {
        "name": name,
        "version": version,
        "lang": "zh",
        "license": f"见 {source.get('url', source.get('repo', ''))}",
        "source": source,
        "evidence_match": "passage",
        "stats": out,
        "documents": documents,
        "questions": "questions.jsonl",
    }
    (root / "manifest.yaml").write_text(
        "# 由 python -m atlas_bench import cmteb 生成（importers/cmteb.py），不要手改\n"
        + yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return out


def import_cmteb(subset: str, out_root: Path, *, per_file: int = PER_FILE) -> tuple[Path, dict]:
    if subset not in SUBSETS:
        raise ValueError(f"没有这个子集：{subset}（可选：{', '.join(SUBSETS)}）")
    try:
        from datasets import load_dataset
        from huggingface_hub import HfApi
    except ImportError as exc:
        raise SystemExit("导入 C-MTEB 需要 datasets 包：uv pip install datasets") from exc

    repo, qrels_repo = f"C-MTEB/{subset}", f"C-MTEB/{subset}-qrels"
    api = HfApi()
    rev, qrels_rev = api.dataset_info(repo).sha, api.dataset_info(qrels_repo).sha
    corpus = load_dataset(repo, split="corpus", revision=rev)
    queries = load_dataset(repo, split="queries", revision=rev)
    qrels = load_dataset(qrels_repo, split="dev", revision=qrels_rev)
    root = out_root / dataset_name(subset)
    stats = write_dataset(
        root,
        name=dataset_name(subset),
        version=(rev or "unknown")[:8],
        source={
            "repo": repo,
            "revision": rev,
            "qrels_repo": qrels_repo,
            "qrels_revision": qrels_rev,
            "url": f"https://huggingface.co/datasets/{repo}",
        },
        passages=zip(corpus["id"], corpus["text"], strict=True),
        queries=zip(queries["id"], queries["text"], strict=True),
        qrels=zip(qrels["qid"], qrels["pid"], qrels["score"], strict=True),
        per_file=per_file,
    )
    return root, stats
