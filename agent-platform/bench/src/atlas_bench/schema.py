from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

__all__ = [
    "Answer",
    "Chunk",
    "Corpus",
    "Document",
    "Evidence",
    "ExperimentConfig",
    "PlatformConfig",
    "Question",
    "VariantConfig",
]


@dataclass(frozen=True)
class Document:
    doc_id: str
    path: str
    sha256: str


@dataclass(frozen=True)
class Corpus:
    name: str
    version: str
    documents: tuple[Document, ...]

    @property
    def content_hash(self) -> str:
        import hashlib

        h = hashlib.sha256()
        for d in sorted(self.documents, key=lambda x: x.doc_id):
            h.update(f"{d.doc_id}\0{d.sha256}\n".encode())
        return h.hexdigest()


@dataclass(frozen=True)
class Evidence:
    doc_id: str
    quote: str | None = None
    page: int | None = None
    passage_id: str | None = None


@dataclass(frozen=True)
class Question:
    id: str
    question: str
    split: str = "test"
    lang: str = "zh"
    task: str = "qa"
    tags: tuple[str, ...] = ()
    reference: str = ""
    answers: tuple[str, ...] = ()
    evidence: tuple[Evidence, ...] = ()
    unanswerable: bool = False
    official: dict[str, Any] = field(default_factory=dict)


@dataclass
class Chunk:
    text: str
    score: float | None = None
    doc_name: str | None = None
    title_path: list[str] = field(default_factory=list)
    child_texts: list[str] = field(default_factory=list)


@dataclass
class Answer:
    text: str
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    citations: list[str] = field(default_factory=list)


class VariantConfig(BaseModel):
    ingest: dict[str, Any] = Field(default_factory=dict)
    retrieval: dict[str, Any] = Field(default_factory=dict)


class PlatformConfig(BaseModel):
    adapter: Literal["atlas"]
    variants: dict[str, VariantConfig]


class ExperimentConfig(BaseModel):
    name: str
    datasets: list[str]
    split: Literal["dev", "test", "all"] = "test"
    top_k: int = 5
    repeats: int = 1
    concurrency: int = 4
    ingest_timeout_s: float = 3600
    generation: Literal["unified", "none"] = "unified"
    generator_model: str = "deepseek-flash"
    judge_model: str = "deepseek-v4-pro"
    retrieval_metrics: list[str] = Field(
        default_factory=lambda: ["hit", "recall", "mrr", "ndcg", "context_chars"]
    )
    generation_metrics: list[str] = Field(
        default_factory=lambda: [
            "crag",
            "refusal",
            "ragas_faithfulness",
            "ragas_factual_correctness",
        ]
    )
    factual_correctness_mode: Literal["recall", "precision", "f1"] = "recall"
    platforms: list[PlatformConfig]
